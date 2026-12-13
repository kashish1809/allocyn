"""Groq client (OpenAI-compatible endpoint, stdlib urllib) with cache, rate limiter and usage accounting.

Security: the API key is read from the environment or the repo-root .env at runtime only. It is
never logged, never written to traces, cache entries or usage reports, and never echoed in errors.
"""
from __future__ import annotations

import hashlib
import json
import os
import random
import re
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

from . import config

BASE_URL = "https://api.groq.com/openai/v1/chat/completions"
MODEL_MAIN = "openai/gpt-oss-120b"
MODEL_FALLBACK = "openai/gpt-oss-20b"
MODEL_VISION = "qwen/qwen3.8-27b"
TPM_LIMIT = 7000          # safety margin under the 8K tokens-per-minute free-tier limit
MAX_RETRIES = 4
USER_AGENT = "allocyn/0.4"


def _load_key() -> str | None:
    key = os.environ.get("GROQ_API_KEY")
    if key:
        return key.strip()
    env = config.REPO_ROOT / ".env"
    if not env.exists():
        return None
    for line in env.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line.startswith("export "):
            line = line[7:]
        if line.startswith("GROQ_API_KEY="):
            return line.split("=", 1)[1].strip().strip('"').strip("'") or None
    return None


_ACCOUNT = re.compile(r"in organization `[^`]*`|org_[A-Za-z0-9]+|service tier `[^`]*`|"
                      r"Need more tokens\?.*$|gsk_[A-Za-z0-9]+", re.S)


def redact(message: str) -> str:
    """Strip account identifiers (organization, tier, upsell links, any key-like token) from API errors."""
    return re.sub(r"\s{2,}", " ", _ACCOUNT.sub("", message or "")).strip()


def canonical(obj) -> str:
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str)


def estimate_tokens(text: str) -> int:
    return max(1, len(text) // 4)


def parse_json_object(text: str) -> dict | None:
    """Parse a JSON object, tolerating code fences or prose around the outermost braces."""
    text = (text or "").strip()
    for candidate in (text, re.sub(r"^```(?:json)?\s*|\s*```$", "", text)):
        try:
            obj = json.loads(candidate)
            return obj if isinstance(obj, dict) else None
        except json.JSONDecodeError:
            pass
    i, j = text.find("{"), text.rfind("}")
    if 0 <= i < j:
        try:
            obj = json.loads(text[i:j + 1])
            return obj if isinstance(obj, dict) else None
        except json.JSONDecodeError:
            return None
    return None


class TokenBucket:
    """Continuous-refill bucket of `rate` tokens per minute."""

    def __init__(self, rate: int = TPM_LIMIT) -> None:
        self.rate = rate
        self.tokens = float(rate)
        self.stamp = time.monotonic()
        self.lock = threading.Lock()

    def take(self, n: int) -> float:
        """Block until n tokens are available; return seconds waited."""
        n = min(n, self.rate)
        waited = 0.0
        while True:
            with self.lock:
                now = time.monotonic()
                self.tokens = min(self.rate, self.tokens + (now - self.stamp) * self.rate / 60.0)
                self.stamp = now
                if self.tokens >= n:
                    self.tokens -= n
                    return waited
                need = (n - self.tokens) * 60.0 / self.rate
            time.sleep(need)
            waited += need

    def adjust(self, estimated: int, actual: int) -> None:
        with self.lock:
            self.tokens -= max(0, actual - estimated)


@dataclass
class ModelUsage:
    live_calls: int = 0
    cache_hits: int = 0
    failures: int = 0
    input_tokens: int = 0            # live calls this run
    output_tokens: int = 0
    cached_input_tokens: int = 0     # original counts of cache entries reused this run
    cached_output_tokens: int = 0
    wait_seconds: float = 0.0


@dataclass
class Usage:
    models: dict[str, ModelUsage] = field(default_factory=dict)
    fallbacks: dict[str, int] = field(default_factory=dict)

    def m(self, model: str) -> ModelUsage:
        return self.models.setdefault(model, ModelUsage())

    def to_json(self) -> dict:
        out = {"models": {}, "fallbacks": dict(self.fallbacks)}
        tot = {"live_calls": 0, "cache_hits": 0, "input_tokens": 0, "output_tokens": 0,
               "cached_input_tokens": 0, "cached_output_tokens": 0}
        for name, u in sorted(self.models.items()):
            d = u.__dict__.copy()
            d["wait_seconds"] = round(d["wait_seconds"], 1)
            d["run_tokens_incl_cached"] = (u.input_tokens + u.output_tokens + u.cached_input_tokens
                                           + u.cached_output_tokens)
            out["models"][name] = d
            for k in tot:
                tot[k] += d[k]
        tot["live_tokens"] = tot["input_tokens"] + tot["output_tokens"]
        tot["run_tokens_incl_cached"] = tot["live_tokens"] + tot["cached_input_tokens"] + tot["cached_output_tokens"]
        out["totals"] = tot
        return out


class LLMError(Exception):
    def __init__(self, status: int | None, message: str, retry_after: float | None = None,
                 exhausted: bool = False) -> None:
        super().__init__(message)
        self.status, self.retry_after, self.exhausted = status, retry_after, exhausted


class LLM:
    """JSON chat calls with cache → live model → fallback model → None (caller uses templates)."""

    def __init__(self, enabled: bool = True, cache_dir: Path | None = None, log=None) -> None:
        self.key = _load_key() if enabled else None
        self.enabled = enabled and bool(self.key)
        self.cache_dir = cache_dir or (config.CACHE_DIR / "llm")
        self.buckets: dict[str, TokenBucket] = {}
        self.usage = Usage()
        self.exhausted: set[str] = set()
        self.log = log or (lambda msg: None)
        self.disabled_reason = None if self.enabled else ("disabled by --no-llm" if not enabled else "GROQ_API_KEY not set")

    # ------------------------------------------------------------------ cache
    def _cache_path(self, model: str, prompt_version: str, facts: dict) -> Path:
        h = hashlib.sha256(canonical({"model": model, "prompt_version": prompt_version, "facts": facts})
                           .encode("utf-8")).hexdigest()
        return self.cache_dir / f"{h}.json"

    def _cache_get(self, path: Path) -> dict | None:
        if not path.exists():
            return None
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None

    def _cache_put(self, path: Path, entry: dict) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(entry, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(path)

    # ------------------------------------------------------------------ http
    def _post(self, body: dict, timeout: float = 90.0) -> dict:
        data = json.dumps(body).encode("utf-8")
        req = urllib.request.Request(BASE_URL, data=data, method="POST", headers={
            "Authorization": f"Bearer {self.key}", "Content-Type": "application/json", "User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            raw = e.read().decode("utf-8", "replace")[:400]
            try:
                msg = json.loads(raw).get("error", {}).get("message", raw)
            except json.JSONDecodeError:
                msg = raw
            msg = redact(msg)
            ra = e.headers.get("retry-after") if e.headers else None
            exhausted = e.code == 429 and ("per day" in msg.lower() or "(tpd)" in msg.lower() or "(rpd)" in msg.lower())
            raise LLMError(e.code, f"HTTP {e.code}: {msg}", float(ra) if ra and ra.replace('.', '', 1).isdigit() else None,
                           exhausted) from None
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            raise LLMError(None, f"network error: {type(e).__name__}") from None

    def _call_live(self, model: str, messages: list[dict], max_out: int, json_mode: bool) -> tuple[str, dict]:
        body: dict = {"model": model, "messages": messages, "max_completion_tokens": max_out, "temperature": 0.2}
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        if model.startswith("openai/gpt-oss"):
            body["reasoning_effort"] = "low"
        est = sum(estimate_tokens(m["content"] if isinstance(m["content"], str) else
                                  canonical([p for p in m["content"] if p.get("type") == "text"]))
                  for m in messages) + max_out
        est += 2000 * sum(1 for m in messages if isinstance(m["content"], list)
                          for p in m["content"] if p.get("type") == "image_url")  # ~2K input tokens per image
        bucket = self.buckets.setdefault(model, TokenBucket())
        self.usage.m(model).wait_seconds += bucket.take(est)
        last: LLMError | None = None
        for attempt in range(MAX_RETRIES):
            try:
                resp = self._post(body)
                u = resp.get("usage") or {}
                bucket.adjust(est, int(u.get("total_tokens") or 0))
                choice = resp["choices"][0]
                text = choice["message"].get("content") or ""
                return text, {"prompt_tokens": int(u.get("prompt_tokens") or 0),
                              "completion_tokens": int(u.get("completion_tokens") or 0),
                              "finish_reason": choice.get("finish_reason")}
            except LLMError as e:
                last = e
                if e.exhausted or (e.status is not None and e.status not in (408, 429) and e.status < 500):
                    raise
                delay = e.retry_after or min(30.0, 2.0 ** attempt + random.random())
                self.log(f"{model}: {e} (retry {attempt + 1} in {delay:.1f}s)")
                time.sleep(delay)
        raise last or LLMError(None, "unknown failure")

    # ------------------------------------------------------------------ public
    def chat_json(self, models: list[str], messages: list[dict], facts: dict, prompt_version: str,
                  max_out: int = 450) -> tuple[dict | None, dict]:
        """Return (parsed JSON or None, meta). Cache first for every model, then live calls in order."""
        meta: dict = {"model": None, "cached": False, "errors": []}
        for model in models:
            entry = self._cache_get(self._cache_path(model, prompt_version, facts))
            if entry and isinstance(entry.get("response"), dict):
                u = self.usage.m(model)
                u.cache_hits += 1
                u.cached_input_tokens += entry["usage"]["prompt_tokens"]
                u.cached_output_tokens += entry["usage"]["completion_tokens"]
                meta.update(model=model, cached=True, usage=entry["usage"])
                return entry["response"], meta
        if not self.enabled:
            meta["errors"].append(self.disabled_reason)
            return None, meta
        for i, model in enumerate(models):
            if model in self.exhausted:
                continue
            u = self.usage.m(model)
            try:
                text, usage = self._call_live(model, messages, max_out, json_mode=True)
            except LLMError as e:
                u.failures += 1
                meta["errors"].append(f"{model}: {e}")
                if e.exhausted:
                    self.exhausted.add(model)
                if i + 1 < len(models):
                    self.usage.fallbacks[f"{model}->{models[i + 1]}"] = self.usage.fallbacks.get(
                        f"{model}->{models[i + 1]}", 0) + 1
                continue
            u.live_calls += 1
            u.input_tokens += usage["prompt_tokens"]
            u.output_tokens += usage["completion_tokens"]
            parsed = parse_json_object(text) if usage["finish_reason"] != "length" else None
            if parsed is None:   # truncated or invalid output is never cached
                u.failures += 1
                meta["errors"].append(f"{model}: invalid JSON (finish_reason={usage['finish_reason']}, "
                                      f"{len(text)} chars: {redact(text[:120])!r})")
                if i + 1 < len(models):
                    self.usage.fallbacks[f"{model}->{models[i + 1]}"] = self.usage.fallbacks.get(
                        f"{model}->{models[i + 1]}", 0) + 1
                continue
            self._cache_put(self._cache_path(model, prompt_version, facts), {
                "model": model, "prompt_version": prompt_version,
                "facts_sha256": hashlib.sha256(canonical(facts).encode("utf-8")).hexdigest(),
                "usage": {"prompt_tokens": usage["prompt_tokens"], "completion_tokens": usage["completion_tokens"]},
                "finish_reason": usage["finish_reason"], "created": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                "response": parsed,
            })
            meta.update(model=model, cached=False, usage=usage)
            return parsed, meta
        return None, meta

    def write_usage(self, path: Path, extra: dict | None = None) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        data = self.usage.to_json()
        data["llm_enabled"] = self.enabled
        if not self.enabled:
            data["disabled_reason"] = self.disabled_reason
        if extra:
            data.update(extra)
        path.write_text(json.dumps(data, indent=1), encoding="utf-8")

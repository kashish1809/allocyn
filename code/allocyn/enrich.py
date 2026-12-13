"""LLM wording on top of the deterministic case result, with per-field validation and template fallback.

The LLM may rewrite: creative recommendation text, proposed-test arms/varied/held_fixed/decision_rule,
and one explanatory sentence appended to the rationale. It never supplies allocations, metrics,
costs, dates, comparison IDs or evidence; any number it writes must already appear in the facts.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from . import config
from . import llm as L
from . import vision
from . import templates as T
from .creative import copy_lines

PROMPT_VERSION = "creative-test-v4"
PROMPTS = Path(__file__).resolve().parent / "prompts"
MAX_INPUT_TOKENS = 1800
MAX_OUTPUT_TOKENS = config.GPT_OSS_MAX_OUTPUT   # reasoning tokens count toward it

_NUM = re.compile(r"(?<![A-Za-z_])\d+(?:[.,]\d+)?")
_WINDOW = re.compile(r"\d{2}:\d{2}(?:\.\d{1,3})?\s*[–-]\s*\d{2}:\d{2}(?:\.\d{1,3})?")
_QUESTION_NUMS = re.compile(
    r"\$[\d,.]+|\b\d{4}-\d{2}-\d{2}\b|\b\d+(?:\.\d+)?%|\b(?:January|February|March|April|May|June|July|August|"
    r"September|October|November|December) \d{1,2}\b")


def normalize_question(q: str) -> str:
    return _QUESTION_NUMS.sub("#", q)


def _numbers(text: str) -> set[str]:
    return {n.replace(",", "") for n in _NUM.findall(text or "")}


def _numbers_ok(text: str, allowed: set[str]) -> bool:
    return _numbers(text) <= allowed


def _clip(s: str | None, n: int) -> str:
    s = (s or "").strip()
    return s if len(s) <= n else s[: n - 1] + "…"


def build_facts(ds, req, result: dict, base_ad: str | None, captions: dict | None) -> dict:
    """Compact, case-number-free facts so repeated questions share one cached call."""
    pr = result["_rules"]
    case_ads = sorted({m["ad_variant_id"] for m in result["decision_metrics_json"]})
    segs = [{"window": s.window, "cta_per_100": s.cta_per_100}
            for s in result["_segments"].get(base_ad, [])][:6] if base_ad else []
    analyzed = [c for c in result["comparisons_json"] if c["status"] == "analyzed"]
    proposed = next((c for c in result["comparisons_json"] if c["status"] == "proposed"), None)
    funded = [a["ad_variant_id"] for a in result["allocations_json"]]
    facts = {
        "objective": req["objective"],
        "success_event": req["success_event"],
        "secondary": {"metric": req["secondary_metric"], "operator": req["secondary_operator"],
                      "limit_pct": req["secondary_limit_pct"]},
        "primary_phrase": T.primary_phrase(req),
        "limit_phrase": T.limit_phrase(req),
        "base_ad": None if not base_ad else {
            "ad_id": base_ad, "brand": ds.ads[base_ad].get("brand"), "cta": ds.ads[base_ad].get("cta"),
            "media": [p.rsplit("/", 1)[-1] for p in ds.ads[base_ad]["media_paths"]],
            "funded": base_ad in funded},
        "other_ads": [{"ad_id": a, "cta": ds.ads[a].get("cta"), "first_line": _clip((copy_lines(ds.ads[a]) or [""])[0], 90),
                       "funded": a in funded} for a in case_ads if a != base_ad][:4],
        "segments": segs,
        "captions": [{"reference": c["reference"], "caption": c["caption"], "visible_text": c["visible_text"]}
                     for c in (captions or {}).get("items", [])],
        "completed_comparison": [{"varied": c["varied"], "held_fixed": c["held_fixed"][:6],
                                  "isolated": len(c["varied"]) == 1,
                                  "arms_meeting_limit": [a["arm_id"] + ":" + "/".join(a["ad_variant_ids"])
                                                         for a in c.get("arm_results", [])
                                                         if a["secondary"]["meets_limit"]]}
                                 for c in analyzed][:2],
        "test_template": None if not proposed else {k: proposed[k] for k in ("arms", "varied", "held_fixed")},
        "template_creative": [{k: r.get(k) for k in ("element", "proposed_change", "reference")}
                              for r in result["creative_recommendations_json"]][:1],
        "rule_types": [t for t in pr.types if t not in ("counting_rule", "budget_statement", "narrative")],
    }
    return facts


def _restriction_text(ds, req, base_ad: str | None) -> str:
    if not base_ad:
        return ""
    texts = []
    for s in ds.case_scopes(req["case_id"]):
        for row in ds.limits_by_pair.get((s["scope_id"], base_ad), []):
            if row["reported_on"] <= req["as_of"] and re.search(r"crop|render|creative|artwork|caption|cue|image",
                                                                  row["reason"] or "", re.I):
                texts.append(_clip(row["reason"], 300))
    return ("Limit notes for the base ad:\n<data kind=\"limit_reason\">\n" + "\n".join(sorted(set(texts))[:2])
            + "\n</data>\n") if texts else ""


def fill(template: str, **values: str) -> str:
    """Replace {name} placeholders only; JSON braces in the template stay literal."""
    for k, v in values.items():
        template = template.replace("{" + k + "}", v)
    return template


def render_messages(ds, req, facts: dict, base_ad: str | None) -> list[dict]:
    system = (PROMPTS / "system.txt").read_text(encoding="utf-8")
    copy = ds.ads[base_ad]["ad_copy"] if base_ad else ""
    user = fill((PROMPTS / "creative_test.txt").read_text(encoding="utf-8"),
                facts=json.dumps(facts, ensure_ascii=False, separators=(",", ":")),
                question=normalize_question(req["question"]),
                ad_copy=_clip(copy, 400),
                restriction_block=_restriction_text(ds, req, base_ad))
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


# --------------------------------------------------------------------------- validation

def _str(x, n: int) -> str | None:
    return x.strip() if isinstance(x, str) and 0 < len(x.strip()) <= n else None


def validate_creative(items, case_ads: set[str], seg_windows: dict[str, list[dict]], allowed: set[str],
                      issues: list[str]) -> list[dict]:
    out = []
    for i, it in enumerate((items if isinstance(items, list) else [])[:2]):
        if not isinstance(it, dict):
            issues.append(f"creative[{i}]: not an object")
            continue
        ad = it.get("ad_variant_id")
        ad = None if ad in (None, "null", "") else str(ad)
        if ad is not None and ad not in case_ads:
            m = re.match(r"(ad_\d+)(?![\d])", ad)   # "ad_13_edit" names an edit of ad_13
            ad = m.group(1) if m and m.group(1) in case_ads else ad
        if ad is not None and ad not in case_ads:
            issues.append(f"creative[{i}]: unknown ad {ad}")
            continue
        element, change = _str(it.get("element"), 80), _str(it.get("proposed_change"), 400)
        reference, reason = _str(it.get("reference"), 240), _str(it.get("reason"), 400)
        if not (element and change):
            issues.append(f"creative[{i}]: missing element or proposed_change")
            continue
        source = ad
        if reference:
            win = _WINDOW.search(reference)
            if win:
                key = re.sub(r"\s*[–-]\s*", "–", win.group(0))
                seg = next((x for x in seg_windows.get(key, []) if ad is None or x["ad_id"] == ad), None)
                if not seg:
                    issues.append(f"creative[{i}]: timestamp {key} is not a segment of {ad}")
                    continue
                reference, source = key, seg["segment_id"]
        text = " ".join(x for x in (change, reason or "", "" if source != ad else (reference or "")) if x)
        if not _numbers_ok(text, allowed):
            issues.append(f"creative[{i}]: numbers not in facts {sorted(_numbers(text) - allowed)}")
            continue
        rec = {"ad_variant_id": ad, "element": element, "proposed_change": change}
        if reference:
            rec["reference"] = reference
        if reason:
            rec["reason"] = reason
        if source:
            rec["source_id"] = source
        out.append(rec)
    return out


_WORSE = re.compile(r"\b(exceed|exceeds|higher cost|rises|increases? (?:the )?cost|worse)\b", re.I)
_BETTER_COST = re.compile(r"\b(lower|lowers|reduces?|falls?|drops?|cheaper|improves?|decreases?)\b", re.I)
_BETTER_VALUE = re.compile(r"\b(raises?|increases?|improves?|higher|grows?)\b", re.I)


def _direction_ok(rule: str, objective: str) -> bool:
    """The switch condition must point the primary metric the right way."""
    if objective == "net_value":
        return bool(_BETTER_VALUE.search(rule)) and not re.search(r"\b(lower|reduces?) net\b", rule, re.I)
    return bool(_BETTER_COST.search(rule)) and not _WORSE.search(rule)


def validate_test(t, allowed: set[str], issues: list[str], limit_words: str = "",
                  objective: str = "cost_per_outcome") -> dict:
    """Per-field validation; a field that fails is left out so the template value stays."""
    if not isinstance(t, dict):
        issues.append("test: missing")
        return {}
    out: dict = {}
    arms, varied, held = t.get("arms"), t.get("varied"), t.get("held_fixed")
    rule = _str(t.get("decision_rule"), 400)
    if isinstance(arms, list) and len(arms) == 2 and all(_str(a, 140) for a in arms) and _numbers_ok(" ".join(arms), allowed):
        out["arms"] = [a.strip() for a in arms]
    else:
        issues.append("test.arms: invalid")
    if isinstance(varied, list) and 1 <= len(varied) <= 3 and all(_str(v, 120) for v in varied) and _numbers_ok(" ".join(varied), allowed):
        out["varied"] = [v.strip() for v in varied]
    else:
        issues.append("test.varied: invalid")
    if isinstance(held, list) and 1 <= len(held) <= 10 and all(_str(h, 80) for h in held) and _numbers_ok(" ".join(held), allowed):
        out["held_fixed"] = [h.strip() for h in held]
    else:
        issues.append("test.held_fixed: invalid")
    if rule and _numbers_ok(rule, allowed) and rule.lower().startswith("switch") and " if " in f" {rule.lower()} " \
            and limit_words in rule and _direction_ok(rule, objective):
        out["decision_rule"] = rule
    else:
        issues.append("test.decision_rule: not a full sentence with the limit phrase")
    return out


# --------------------------------------------------------------------------- entry point

def needs_llm(result: dict) -> bool:
    from .agent import wants_test
    from .creative import needs_creative
    pr = result["_rules"]
    return needs_creative(pr) or wants_test(pr)


PRIORITY_LABELS = {0: "test with price or deadline", 1: "creative restriction", 2: "other test", 3: "other creative"}


def priority(ds, req, result: dict) -> int:
    """Value tier of an LLM-flagged case (lower runs first and gets the stronger model while it lasts)."""
    pr = result["_rules"]
    proposed = [c for c in result["comparisons_json"] if c["status"] == "proposed"]
    if any("estimated_cost_usd" in c or "fits_deadline" in c for c in proposed) or \
            (proposed and any(pr.has(t) for t in ("test_price", "test_date", "test_slot"))):
        return 0
    if any(pr.has(t) for t in ("creative_requirement", "creative_condition")) or \
            _restriction_text(ds, req, result["_base_ad"]):
        return 1
    if proposed:
        return 2
    return 3


def enrich(ds, req, result: dict, llm: L.LLM, base_ad: str | None,
           models: list[str] | None = None) -> dict:
    """Mutate `result` in place with validated LLM wording; return a trace record."""
    record: dict = {"called": False}
    if not needs_llm(result):
        record["skipped"] = "no creative or test need"
        return record
    models = models or [L.MODEL_MAIN, L.MODEL_FALLBACK]
    captions = vision.caption_ad(ds, llm, base_ad) if base_ad else None
    record["vision"] = None if not captions else {"model": captions["model"], "cached": captions["cached"],
                                                 "items": captions["items"]}
    facts = build_facts(ds, req, result, base_ad, captions)
    messages = render_messages(ds, req, facts, base_ad)
    est = sum(L.estimate_tokens(m["content"]) for m in messages)
    if est > MAX_INPUT_TOKENS:          # trim the bulkiest optional facts until the prompt fits
        for key in ("other_ads", "captions", "completed_comparison", "segments"):
            facts[key] = facts[key][:1] if isinstance(facts[key], list) else facts[key]
            messages = render_messages(ds, req, facts, base_ad)
            est = sum(L.estimate_tokens(m["content"]) for m in messages)
            if est <= MAX_INPUT_TOKENS:
                break
    record.update(called=True, est_input_tokens=est)
    key_facts = {"facts": facts, "question": normalize_question(req["question"]),
                 "restriction": _restriction_text(ds, req, base_ad)}
    out, meta = llm.chat_json(models, messages, key_facts, PROMPT_VERSION,
                              max_out=MAX_OUTPUT_TOKENS)
    record["meta"] = meta
    if out is None:
        record["fallback"] = "templates (no LLM response)"
        return record

    # Numbers the LLM may repeat: those already in the facts, the template texts and the request limit.
    allowed = _numbers(json.dumps(facts)) | _numbers(json.dumps(result["comparisons_json"])) \
        | _numbers(json.dumps(result["creative_recommendations_json"])) | _numbers(ds.ads[base_ad]["ad_copy"] if base_ad else "")
    allowed |= {str(int(x)) if float(x).is_integer() else str(x) for x in [req["secondary_limit_pct"]] if x is not None}
    case_ads = {m["ad_variant_id"] for m in result["decision_metrics_json"]}
    seg_windows: dict[str, list[dict]] = {}
    for segs in result["_segments"].values():
        for sg in segs:
            seg_windows.setdefault(sg.window, []).append({"segment_id": sg.segment_id, "ad_id": sg.ad_id})
    issues: list[str] = []
    applied = []

    confounded = any(c["status"] == "analyzed" and len(c["varied"]) > 1 for c in result["comparisons_json"])
    if confounded:   # never let wording claim a multi-element test isolated one element
        # Any statement about what the earlier test showed must admit the elements changed together.
        mention = re.compile(r"(prior|previous|completed|finished|past|historical|earlier) (a/b )?(test|comparison)", re.I)
        admits = re.compile(r"together|both|several|confound|also changed|at once|alongside", re.I)

        class _Claim:
            @staticmethod
            def search(text: str) -> bool:
                return bool(mention.search(text)) and not admits.search(text) or bool(
                    re.search(r"isolated (the )?(cup|single|one element)", text, re.I))
        claim = _Claim
        for it in out.get("creative") or []:
            if isinstance(it, dict) and claim.search(f"{it.get('reason', '')} {it.get('proposed_change', '')}"):
                it["element"] = None
                issues.append("creative: claims a confounded test isolated one element")
        if isinstance(out.get("rationale_note"), str) and claim.search(out["rationale_note"]):
            out["rationale_note"] = None
            issues.append("rationale_note: claims a confounded test isolated one element")
    recs = validate_creative(out.get("creative"), case_ads, seg_windows, allowed, issues)
    if recs:
        result["creative_recommendations_json"] = recs
        applied.append("creative")
        for r in recs:
            sid = r.get("source_id") or ""
            if sid.startswith("video-segment") and sid not in {e["source_id"] for e in result["evidence_refs_json"]}:
                result["evidence_refs_json"].append({"source_id": sid, "detail": f"Segment {r['reference']} cited by the creative idea"})

    proposed = next((c for c in result["comparisons_json"] if c["status"] == "proposed"), None)
    if proposed is not None:
        t = validate_test(out.get("test"), allowed, issues, T.limit_phrase(req), req["objective"])
        if t:
            merged = {k: t.get(k, proposed[k]) for k in ("arms", "varied", "held_fixed")}
            costs = {k: proposed[k] for k in ("estimated_cost_usd", "available_for_test_usd", "fits_budget",
                                              "fits_deadline") if k in proposed}
            rule = t.get("decision_rule", proposed["decision_rule"])
            proposed.clear()
            proposed.update({"status": "proposed", "comparison_id": None, **merged, **costs, "decision_rule": rule})
            applied += [f"test.{k}" for k in t]

    note = _str(out.get("rationale_note"), 360)
    if note and _numbers_ok(note, set()):
        result["rationale"] = result["rationale"].rstrip() + " " + note
        applied.append("rationale_note")
    elif note:
        issues.append("rationale_note: contains numbers")
    record.update(applied=applied, issues=issues)
    return record

"""Image captions and video keyframe captions via the Groq vision model, once per ad (cached)."""
from __future__ import annotations

import base64
import hashlib
import subprocess
from pathlib import Path

from . import config
from .data import Dataset
from .llm import LLM, MODEL_VISION

PROMPT_VERSION = "vision-v1"
MAX_IMAGES = 3
FRAME_WIDTH = 512
PROMPTS = Path(__file__).resolve().parent / "prompts"


def _media_file(rel: str) -> Path:
    return config.DATASET_DIR / rel


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]


def keyframe_times(ds: Dataset, ad_id: str) -> list[int]:
    """Segment start bounds of the ad's video (all deliveries), first three, nudged past a black frame."""
    starts = sorted({v["segment_start_ms"] for d in ds.deliveries.values() if d["ad_id"] == ad_id
                     for v in ds.segments_by_delivery.get(d["delivery_id"], [])})
    return [s + (300 if s == 0 else 100) for s in starts[:MAX_IMAGES]] or [500]


def _frame(video: Path, ms: int) -> Path | None:
    out = config.CACHE_DIR / "keyframes" / f"{video.stem}_{ms}.jpg"
    if out.exists():
        return out
    out.parent.mkdir(parents=True, exist_ok=True)
    cmd = ["ffmpeg", "-loglevel", "error", "-y", "-ss", f"{ms / 1000:.3f}", "-i", str(video),
           "-frames:v", "1", "-vf", f"scale={FRAME_WIDTH}:-2", str(out)]
    try:
        subprocess.run(cmd, check=True, timeout=60)
    except (subprocess.SubprocessError, OSError):
        return None
    return out if out.exists() else None


def _small_image(img: Path) -> Path:
    out = config.CACHE_DIR / "keyframes" / f"img_{img.stem}_{FRAME_WIDTH}.jpg"
    if out.exists():
        return out
    out.parent.mkdir(parents=True, exist_ok=True)
    try:
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(img), "-vf",
                        f"scale='min({FRAME_WIDTH},iw)':-2", str(out)], check=True, timeout=60)
        return out
    except (subprocess.SubprocessError, OSError):
        return img


# Typical caption length in the vision cache; used only to size dry-run prompts.
_DRY_CAPTION = "placeholder " * 22


def caption_ad(ds: Dataset, llm: LLM, ad_id: str) -> dict | None:
    """{"kind", "items": [{"reference", "caption", "visible_text", "media"}]} or None when unavailable.

    Memoized per run on the LLM object, so a later lookup neither repeats a call nor re-counts usage.
    """
    key = ("caption", ad_id)
    if key not in llm.memo:
        llm.memo[key] = _caption_ad(ds, llm, ad_id)
    return llm.memo[key]


def _caption_ad(ds: Dataset, llm: LLM, ad_id: str) -> dict | None:
    ad = ds.ads[ad_id]
    frames: list[tuple[str, Path, str]] = []   # (reference label, file, media rel path)
    kind = "still images"
    for rel in ad["media_paths"]:
        f = _media_file(rel)
        if not f.exists():
            continue
        if rel.lower().endswith((".mp4", ".mov", ".webm")):
            kind = "video keyframes at segment bounds"
            from .creative import fmt_ms
            for ms in keyframe_times(ds, ad_id):
                fr = _frame(f, ms)
                if fr:
                    frames.append((fmt_ms(ms), fr, rel))
        else:
            frames.append((rel.rsplit("/", 1)[-1], _small_image(f), rel))
        if len(frames) >= MAX_IMAGES:
            break
    frames = frames[:MAX_IMAGES]
    if not frames:
        return None
    facts = {"ad_id": ad_id, "media": [(lbl, rel, _sha(_media_file(rel))) for lbl, _, rel in frames],
             "kind": kind}
    from .enrich import fill
    text = fill((PROMPTS / "vision_caption.txt").read_text(encoding="utf-8"), n=str(len(frames)), kind=kind)
    content: list[dict] = [{"type": "text", "text": text}]
    for _, path, _ in frames:
        b64 = base64.b64encode(path.read_bytes()).decode("ascii")
        content.append({"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}})
    out, meta = llm.chat_json([MODEL_VISION], [{"role": "user", "content": content}], facts, PROMPT_VERSION,
                              max_out=120 * len(frames))
    if llm.dry_run and out is None and meta.get("planned"):
        out = {"images": [{"index": i + 1, "caption": _DRY_CAPTION, "visible_text": ""} for i in range(len(frames))]}
    if not out or not isinstance(out.get("images"), list):
        return None
    items = []
    for i, (lbl, _, rel) in enumerate(frames):
        got = next((x for x in out["images"] if isinstance(x, dict) and x.get("index") == i + 1),
                   out["images"][i] if i < len(out["images"]) and isinstance(out["images"][i], dict) else {})
        items.append({"reference": lbl, "media": rel, "caption": str(got.get("caption", ""))[:300],
                      "visible_text": str(got.get("visible_text", ""))[:160]})
    return {"kind": kind, "items": items, "model": meta.get("model"), "cached": meta.get("cached")}

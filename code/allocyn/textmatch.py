"""Deterministic token matching between rule phrases and ad creative text."""
from __future__ import annotations

import re

_STOP = {
    "the", "and", "for", "with", "use", "your", "you", "our", "this", "that", "from", "into", "are", "can",
    "its", "their", "per", "any", "all", "now", "new", "see", "out", "get", "has", "have", "was", "will",
    "media", "jpg", "mp4", "png", "ad", "ads", "app", "creative", "copy", "wording", "visual",
}
_NEGATION = re.compile(r"\b(?:no|without|not)\s+([a-z][a-z -]*)", re.I)


def stems(text: str) -> set[str]:
    """Lowercase word stems: alphabetic tokens of 3+ chars, stopwords dropped, cut to 5 chars."""
    out = set()
    for tok in re.findall(r"[a-z]+", (text or "").lower()):
        if len(tok) < 3 or tok in _STOP:
            continue
        out.add(tok[:5])
    return out


def media_name(ad: dict) -> str:
    return " ".join(p.rsplit("/", 1)[-1].rsplit(".", 1)[0] for p in ad.get("media_paths", []))


def ad_text(ad: dict) -> str:
    return " ".join([ad.get("ad_copy") or "", ad.get("cta") or "", media_name(ad)])


def split_phrase(phrase: str) -> tuple[set[str], set[str]]:
    """(wanted stems, forbidden stems); words after no/without/not are forbidden."""
    forbidden = set()
    for m in _NEGATION.finditer(phrase):
        forbidden |= stems(m.group(1))
    wanted = stems(_NEGATION.sub(" ", phrase)) - forbidden
    return wanted, forbidden


def best_match(phrase: str, ads: list[dict]) -> tuple[list[str], dict[str, tuple[int, int]]]:
    """Ads that best fit `phrase`.

    Score = (stems shared with copy/CTA/media name minus forbidden stems present,
             stems shared with the media file name). The second part breaks ties in
    favour of the creative whose own name carries the phrase. An empty result means
    no ad shares a wanted stem.
    """
    want, forbid = split_phrase(phrase)
    scores = {}
    for a in ads:
        text = stems(ad_text(a))
        scores[a["ad_id"]] = (len(want & text) - len(forbid & text), len(want & stems(media_name(a))))
    top = max(scores.values(), default=(0, 0))
    best = [ad for ad, s in scores.items() if s == top and top[0] > 0]
    return best, scores

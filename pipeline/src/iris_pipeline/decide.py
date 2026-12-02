"""Auto-approve or escalate to a human, with reasons."""

from __future__ import annotations

import hashlib

from .config import Pack, Tier


def _preview(sentence: str, words: int = 12) -> str:
    parts = sentence.split()
    return " ".join(parts[:words]) + (" …" if len(parts) > words else "")


def in_sample(slug: str, rate: float) -> bool:
    """Deterministic: the same article is always in or out of the sample."""
    bucket = int(hashlib.sha256(slug.encode()).hexdigest()[:8], 16) / 0xFFFFFFFF
    return bucket < rate


def escalation_reasons(
    *,
    slug: str,
    title: str,
    tier: Tier,
    pack: Pack,
    gate: str,
    cut_in_lead: bool,
    read: dict,
    factcheck_issues: list[dict],
    people_in_images: int,
    calibrating: bool,
) -> list[str]:
    reasons: list[str] = []
    if calibrating:
        reasons.append(f"calibration: fewer than {tier.review.calibration_packs} packs published, so every article is reviewed")
    if title in pack.watch:
        reasons.append("on the pack's watch list")
    if gate == "rewrite-required":
        reasons.append("rewrite-required topic")
    if cut_in_lead:
        reasons.append("the opening paragraph was cut")
    if read["paragraphs"] < tier.length.min_paragraphs or read["words"] < tier.length.min_words:
        reasons.append(f"too thin after cuts ({read['paragraphs']} paragraphs, {read['words']} words)")
    if factcheck_issues:
        reasons.append(f"fact check found {len(factcheck_issues)} new or changed claim(s)")
    if not (tier.reading_level.fk_grade_min <= read["grade"] <= tier.reading_level.fk_grade_max):
        reasons.append(f"reading grade {read['grade']} outside {tier.reading_level.fk_grade_min}-{tier.reading_level.fk_grade_max}")
    if read["longest_sentence_words"] > tier.reading_level.max_sentence_words + 5:
        reasons.append(f"a sentence has {read['longest_sentence_words']} words: \"{_preview(read.get('longest_sentence', ''))}\"")
    if people_in_images and tier.images.escalate_people:
        reasons.append(f"{people_in_images} photo(s) of real people")
    if not reasons and in_sample(slug, tier.review.sample_rate):
        reasons.append("random sample of auto-approved articles")
    return reasons

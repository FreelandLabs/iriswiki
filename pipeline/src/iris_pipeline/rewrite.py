"""Kid rewrite, fact check and readability."""

from __future__ import annotations

import json
import re

from .clean import LINK_RE, Section, strip_links
from .config import Tier, load_prompt


def rewrite(llm, title: str, sections: list[Section], allowed_links: set[str], tier: Tier) -> dict:
    source = {"title": title, "sections": [{"heading": s.heading, "paragraphs": s.paragraphs} for s in sections]}
    system = load_prompt(
        "rewrite",
        max_sentence_words=tier.reading_level.max_sentence_words,
        max_sections=tier.length.max_sections,
    )
    out = llm.json(system, "SOURCE JSON:" + json.dumps(source, ensure_ascii=False), max_tokens=6000)
    sections_out = []
    for s in out.get("sections", [])[: tier.length.max_sections]:
        paras = [_keep_known_links(str(p), allowed_links) for p in s.get("paragraphs", []) if str(p).strip()]
        if paras:
            sections_out.append({"heading": str(s.get("heading", "")).strip(), "paragraphs": paras})
    text_words = " ".join(strip_links(p) for s in sections_out for p in s["paragraphs"]).lower()
    glossary = [
        {"word": str(g["word"]).strip(), "definition": str(g["definition"]).strip()}
        for g in out.get("glossary", [])
        if isinstance(g, dict) and g.get("word") and g.get("definition") and str(g["word"]).lower() in text_words
    ][:6]
    return {
        "summary": strip_links(str(out.get("summary", "")).strip()),
        "sections": sections_out,
        "glossary": glossary,
    }


def simplify_again(llm, kid: dict, grade: float, allowed_links: set[str], tier: Tier) -> dict:
    """Second pass when the first rewrite reads above the tier's level. Same facts, simpler words."""
    system = load_prompt(
        "rewrite",
        max_sentence_words=tier.reading_level.max_sentence_words - 4,
        max_sections=tier.length.max_sections,
    )
    note = (f"This text measured US grade {grade}, which is too hard. Rewrite it for a grade 2-3 reader: "
            "shorter sentences, everyday words, the same facts and no new ones.\n\nSOURCE JSON:")
    out = llm.json(system, note + json.dumps({"title": "", "sections": kid["sections"]}, ensure_ascii=False),
                   max_tokens=6000)
    sections = []
    for s in out.get("sections", [])[: tier.length.max_sections]:
        paras = [_keep_known_links(str(p), allowed_links) for p in s.get("paragraphs", []) if str(p).strip()]
        if paras:
            sections.append({"heading": str(s.get("heading", "")).strip(), "paragraphs": paras})
    if not sections:
        return kid
    return {"summary": strip_links(str(out.get("summary", "")).strip()) or kid["summary"],
            "sections": sections, "glossary": kid["glossary"]}


def _keep_known_links(text: str, allowed: set[str]) -> str:
    allowed_low = {a.lower() for a in allowed}

    def repl(m: re.Match) -> str:
        target, label = m.group(1).strip(), m.group(2)
        return m.group(0) if target.lower() in allowed_low else label

    return LINK_RE.sub(repl, text)


def factcheck(llm, source_text: str, rewrite_out: dict) -> list[dict]:
    rewritten = "\n\n".join(
        [rewrite_out["summary"]]
        + [strip_links(p) for s in rewrite_out["sections"] for p in s["paragraphs"]]
    )
    user = f"SOURCE:\n{strip_links(source_text)}\n\nREWRITE:\n{rewritten}"
    out = llm.json(load_prompt("factcheck"), user)
    return [i for i in out.get("issues", []) if isinstance(i, dict) and i.get("claim")]


def syllables(word: str) -> int:
    w = re.sub(r"[^a-z]", "", word.lower())
    if not w:
        return 0
    if len(w) <= 3:
        return 1
    w = re.sub(r"(?:[^laeiouy]es|ed|[^laeiouy]e)$", "", w)
    w = re.sub(r"^y", "", w)
    return max(1, len(re.findall(r"[aeiouy]+", w)))


def fk_grade(text: str) -> float:
    """Flesch-Kincaid grade level (offline; no downloads needed)."""
    sentences = [s for s in re.split(r"(?<=[.!?])\s+", text.strip()) if s.strip()]
    words = []
    for sentence in sentences:
        for i, w in enumerate(re.findall(r"[A-Za-z][A-Za-z'-]*", sentence)):
            # Names (capitalised words not starting the sentence) are not "hard words" for a child.
            if i > 0 and w[0].isupper():
                continue
            words.append(w)
    if not sentences or not words:
        return 0.0
    syl = sum(syllables(w) for w in words)
    return 0.39 * len(words) / len(sentences) + 11.8 * syl / len(words) - 15.59


def readability(rewrite_out: dict) -> dict:
    paras = [strip_links(p) for s in rewrite_out["sections"] for p in s["paragraphs"]]
    text = " ".join(paras)
    sentences = [x for x in re.split(r"(?<=[.!?])\s+", text) if x.strip()]
    longest = max((len(x.split()) for x in sentences), default=0)
    return {
        "grade": round(fk_grade(text), 1) if text else 0.0,
        "longest_sentence_words": longest,
        "paragraphs": len(paras),
        "words": len(text.split()),
    }

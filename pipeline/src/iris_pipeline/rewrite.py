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
    """Extra pass when a rewrite reads above the tier's level. Same facts, simpler words.
    Tells the model exactly which sentences and words are pulling the score up."""
    system = load_prompt(
        "rewrite",
        max_sentence_words=max(10, tier.reading_level.max_sentence_words - 6),
        max_sections=tier.length.max_sections,
    )
    skip = _glossary_words(kid)
    text = " ".join(strip_links(p) for s in kid["sections"] for p in s["paragraphs"])
    hard = hardest_sentences(text, skip, 6)
    words = hard_words(text, skip, 15)
    note = (f"This text measured US grade {grade}; the target is grade {tier.reading_level.fk_grade_max} or lower. "
            "Rewrite it for a grade 2-3 reader. Keep every fact and add none.\n"
            "- Split long sentences into two or three short ones (about 8 to 12 words each).\n"
            "- Swap long words for short everyday ones (\"about\" not \"approximately\", \"live\" not \"inhabit\", "
            "\"lots of\" not \"numerous\"). Keep names and the glossary words as they are.\n"
            + ("- These sentences are the hardest; fix them first:\n" + "\n".join(f"  * {s}" for s in hard) + "\n" if hard else "")
            + ("- Try to replace or explain these long words: " + ", ".join(words) + "\n" if words else "")
            + "\nSOURCE JSON:")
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


def _sentences(text: str) -> list[str]:
    return [s for s in re.split(r"(?<=[.!?])\s+", text.strip()) if s.strip()]


def _scored_words(sentence: str, skip: set[str]) -> list[str]:
    out = []
    for i, w in enumerate(re.findall(r"[A-Za-z][A-Za-z'-]*", sentence)):
        # Names (capitalised words not starting the sentence) are not "hard words" for a child,
        # and neither are glossary words: the page explains them with a tap.
        if (i > 0 and w[0].isupper()) or w.lower() in skip:
            continue
        out.append(w)
    return out


def _glossary_words(kid: dict) -> set[str]:
    words: set[str] = set()
    for g in kid.get("glossary", []):
        for w in re.findall(r"[A-Za-z][A-Za-z'-]*", str(g.get("word", ""))):
            words.add(w.lower())
    return words


def hardest_sentences(text: str, skip: set[str] = frozenset(), n: int = 6) -> list[str]:
    scored = []
    for s in _sentences(text):
        ws = _scored_words(s, set(skip))
        if ws:
            scored.append((0.39 * len(ws) + 11.8 * sum(syllables(w) for w in ws) / len(ws), s))
    return [s for _, s in sorted(scored, reverse=True)[:n]]


def hard_words(text: str, skip: set[str] = frozenset(), n: int = 15) -> list[str]:
    seen: list[str] = []
    for s in _sentences(text):
        for w in _scored_words(s, set(skip)):
            if syllables(w) >= 3 and w.lower() not in seen:
                seen.append(w.lower())
    return seen[:n]


def fk_grade(text: str, skip: set[str] = frozenset()) -> float:
    """Flesch-Kincaid grade level (offline; no downloads needed). Words in `skip` aren't scored."""
    sentences = _sentences(text)
    words = [w for s in sentences for w in _scored_words(s, set(skip))]
    if not sentences or not words:
        return 0.0
    syl = sum(syllables(w) for w in words)
    return 0.39 * len(words) / len(sentences) + 11.8 * syl / len(words) - 15.59


def readability(rewrite_out: dict) -> dict:
    paras = [strip_links(p) for s in rewrite_out["sections"] for p in s["paragraphs"]]
    text = " ".join(paras)
    sentences = [x for x in re.split(r"(?<=[.!?])\s+", text) if x.strip()]
    longest_text = max(sentences, key=lambda x: len(x.split()), default="")
    longest = len(longest_text.split())
    return {
        "longest_sentence": longest_text,
        "grade": round(fk_grade(text, _glossary_words(rewrite_out)), 1) if text else 0.0,
        "longest_sentence_words": longest,
        "paragraphs": len(paras),
        "words": len(text.split()),
    }

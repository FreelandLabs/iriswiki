"""Topic gate and paragraph screening. Anything over a limit is cut automatically."""

from __future__ import annotations

from dataclasses import dataclass, field

from .clean import Section, strip_links
from .config import CATEGORIES, Pack, Tier, load_prompt


@dataclass
class GateResult:
    decision: str  # "exclude" | "rewrite-required" | "pass"
    reason: str = ""


def topic_gate(title: str, categories: list[str], tier: Tier, pack: Pack) -> GateResult:
    if title in pack.exclude_titles:
        return GateResult("exclude", "listed in the pack's exclude_titles")
    cats = [c.lower() for c in categories]
    for rule in tier.excluded_categories:
        for c in cats:
            if rule.lower() in c:
                return GateResult("exclude", f"category '{c}' matches excluded '{rule}'")
    for rule in tier.rewrite_required_categories:
        for c in cats:
            if rule.lower() in c:
                return GateResult("rewrite-required", f"category '{c}' matches '{rule}'")
    return GateResult("pass")


@dataclass
class ScreenResult:
    sections: list[Section]
    cut: list[dict] = field(default_factory=list)
    cut_in_lead: bool = False
    max_scores: dict[str, int] = field(default_factory=dict)


def screen_sections(llm, sections: list[Section], tier: Tier, limits: dict[str, int]) -> ScreenResult:
    """Score every paragraph; drop those over the limits. Keyword hits are cut without asking the model."""
    flat: list[tuple[int, int, str]] = []
    for si, s in enumerate(sections):
        for pi, p in enumerate(s.paragraphs):
            flat.append((si, pi, p))

    keep = [True] * len(flat)
    cut: list[dict] = []
    max_scores = {c: 0 for c in CATEGORIES}

    for idx, (_, _, p) in enumerate(flat):
        low = p.lower()
        hit = next((w for w in tier.keyword_cut if w.lower() in low), None)
        if hit:
            keep[idx] = False
            cut.append({"paragraph": strip_links(p), "why": f"keyword '{hit}'"})

    to_score = [i for i in range(len(flat)) if keep[i]]
    for start in range(0, len(to_score), 40):
        batch = to_score[start : start + 40]
        user = "\n".join(f"[{n}] {strip_links(flat[i][2])}" for n, i in enumerate(batch))
        result = llm.json(load_prompt("classify"), user)
        by_index = {int(r.get("i", -1)): r for r in result.get("scores", [])}
        for n, i in enumerate(batch):
            row = by_index.get(n)
            if row is None:
                keep[i] = False  # unscored = unsafe
                cut.append({"paragraph": strip_links(flat[i][2]), "why": "model returned no score"})
                continue
            over = []
            for c in CATEGORIES:
                score = int(row.get(c, 0) or 0)
                max_scores[c] = max(max_scores[c], score)
                if score > limits.get(c, 0):
                    over.append(f"{c}={score}")
            if over:
                keep[i] = False
                cut.append({"paragraph": strip_links(flat[i][2]), "why": ", ".join(over) + (
                    f" ({row.get('why')})" if row.get("why") else "")})

    new_sections = [Section(heading=s.heading) for s in sections]
    cut_in_lead = False
    for idx, (si, pi, p) in enumerate(flat):
        if keep[idx]:
            new_sections[si].paragraphs.append(p)
        elif si == 0 and pi == 0:
            cut_in_lead = True
    return ScreenResult(
        sections=[s for s in new_sections if s.paragraphs],
        cut=cut,
        cut_in_lead=cut_in_lead,
        max_scores=max_scores,
    )

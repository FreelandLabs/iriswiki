"""Run one article through every stage and write its file."""

from __future__ import annotations

from datetime import datetime, timezone

from . import store, wiki
from .clean import Section, clean_html, strip_links
from .config import Pack, Tier, effective_limits, slugify
from .decide import escalation_reasons
from .images import process_images
from .review_actions import apply_fixes
from .rewrite import factcheck, readability, rewrite, simplify_again
from .screen import screen_sections, topic_gate


def now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def process_article(llm, requested_title: str, pack: Pack, tier: Tier, calibrating: bool,
                    force: bool = False, with_images: bool = True) -> dict:
    page = wiki.fetch_article(requested_title)
    if page is None:
        return {"title": requested_title, "status": "missing"}

    canonical = page.canonical_title or page.title
    slug = slugify(canonical)
    redirect_note = "" if canonical.casefold() == requested_title.casefold() else f"'{requested_title}' redirects to '{canonical}'"
    existing = store.load(slug)
    if existing and not force and existing["source"]["revision"] == page.revision:
        if pack.pack not in existing["packs"]:
            existing["packs"].append(pack.pack)
            store.save(existing)
        return {"title": page.title, "slug": slug, "status": "unchanged",
                "why": (redirect_note + " (already processed)") if redirect_note else ""}

    base = {
        "slug": slug,
        "title": canonical,
        "aliases": sorted({requested_title, page.title, page.requested_title} - {""}),
        "packs": sorted(set((existing or {}).get("packs", [])) | {pack.pack}),
        "tier": tier.tier,
        "source": {
            "wiki": page.wiki,
            "title": page.title,
            "revision": page.revision,
            "url": page.url,
            "history_url": page.history_url,
            "license": "CC BY-SA 4.0",
        },
        "processed_at": now(),
        "model": getattr(llm, "model", "unknown"),
    }

    gate = topic_gate(page.title, page.categories, tier, pack)
    if gate.decision == "exclude":
        article = {**base, "summary": "", "sections": [], "glossary": [], "images": [],
                   "checks": {"gate": gate.decision, "gate_reason": gate.reason},
                   "review": {"decision": "excluded", "reasons": [gate.reason], "by": "pipeline", "at": now(), "notes": ""}}
        store.save(article)
        return {"title": page.title, "slug": slug, "status": "excluded", "why": gate.reason}

    cleaned = clean_html(page.title, page.html, tier.drop_sections)
    limits = effective_limits(tier, pack)
    screened = screen_sections(llm, cleaned.sections, tier, limits)
    source_text = "\n\n".join(
        "\n\n".join(([f"## {s.heading}"] if s.heading else []) + s.paragraphs) for s in screened.sections
    )

    if not screened.sections:
        kid = {"summary": "", "sections": [], "glossary": []}
        issues: list[dict] = []
        fixes_applied = []
    else:
        kid = rewrite(llm, base["title"], screened.sections, cleaned.links, tier)
        # Screen the rewrite too: the model must not reintroduce anything.
        rescreen = screen_sections(
            llm, [Section(heading=s["heading"], paragraphs=s["paragraphs"]) for s in kid["sections"]], tier, limits
        )
        kid["sections"] = [{"heading": s.heading, "paragraphs": s.paragraphs} for s in rescreen.sections]
        screened.cut.extend({**c, "why": "after rewrite: " + c["why"]} for c in rescreen.cut)
        # Up to two "simpler, please" passes, each told which sentences and words are hardest. Keep the best.
        grade = readability(kid)["grade"]
        for _ in range(2):
            if grade <= tier.reading_level.fk_grade_max:
                break
            simpler = simplify_again(llm, kid, grade, cleaned.links, tier)
            simpler_grade = readability(simpler)["grade"]
            if simpler_grade >= grade:
                break
            kid, grade = simpler, simpler_grade
        issues = factcheck(llm, source_text, kid)
        # Apply the fact checker's own corrections, then check once more. Only what's still wrong goes to a person.
        fixes_applied: list[dict] = []
        if issues:
            kid, fixes_applied, _ = apply_fixes(kid, issues)
            if fixes_applied:
                issues = factcheck(llm, source_text, kid)

    read = readability(kid)
    img = process_images(llm, base["title"], cleaned.images, tier) if with_images and kid["sections"] else None

    reasons = escalation_reasons(
        slug=slug, title=requested_title, tier=tier, pack=pack, gate=gate.decision,
        cut_in_lead=screened.cut_in_lead, read=read, factcheck_issues=issues,
        people_in_images=img.people if img else 0, calibrating=calibrating,
    )
    if not kid["sections"]:
        reasons.insert(0, "nothing left after screening")

    article = {
        **base,
        "summary": kid["summary"],
        "sections": kid["sections"],
        "glossary": kid["glossary"],
        "images": img.kept if img else [],
        "checks": {
            "gate": gate.decision,
            "gate_reason": gate.reason,
            "limits": limits,
            "max_scores": screened.max_scores,
            "cut": screened.cut,
            "dropped_sections": cleaned.dropped_sections,
            "images_dropped": img.dropped if img else [],
            "factcheck_issues": issues,
            "fixes_applied": fixes_applied,
            "readability": read,
        },
        "original": {
            "sections": [{"heading": s.heading, "paragraphs": [strip_links(p) for p in s.paragraphs]}
                         for s in cleaned.sections],
        },
        "review": {
            "decision": "pending" if reasons else "auto-approved",
            "reasons": reasons,
            "by": "" if reasons else "pipeline",
            "at": "" if reasons else now(),
            "notes": "",
        },
    }
    store.save(article)
    return {"title": page.title, "slug": slug, "status": article["review"]["decision"], "why": "; ".join(reasons)}

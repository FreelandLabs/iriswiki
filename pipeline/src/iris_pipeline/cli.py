"""Command line: iris check-pack | run-pack | status | publish-pack | refresh | suggest."""

from __future__ import annotations

from collections import Counter
from datetime import date
from typing import Optional

import typer

from . import store, wiki
from .config import PACKS_DIR, REPORTS_DIR, all_packs, load_pack, load_prompt, load_tier, set_pack_status, slugify
from .llm import get_llm
from .process import process_article
from .store import APPROVED, DECIDED

app = typer.Typer(add_completion=False, help="KidzNook content pipeline (the iris command is named after the mascot)")


def _calibrating(tier_name: str) -> bool:
    tier = load_tier(tier_name)
    published = sum(1 for p in all_packs() if p.status == "published")
    return published < tier.review.calibration_packs


@app.command("check-pack")
def check_pack(pack_path: str) -> None:
    """Check that every title in a pack exists on English Wikipedia."""
    pack = load_pack(pack_path)
    found = wiki.titles_exist(pack.articles)
    missing = [t for t, v in found.items() if v is None]
    redirected = {t: v for t, v in found.items() if v and v != t}
    for t, v in redirected.items():
        typer.echo(f"  redirect  {t} -> {v}  (both names point to the same article; keep one)")
    for t in missing:
        typer.secho(f"  MISSING   {t}", fg="red")
    typer.echo(f"{len(pack.articles) - len(missing)}/{len(pack.articles)} titles found.")
    if missing:
        raise typer.Exit(1)


@app.command("run-pack")
def run_pack(
    pack_path: str,
    limit: Optional[int] = typer.Option(None, help="Process at most N articles (for trying things out)."),
    only: Optional[str] = typer.Option(None, help="Process a single title."),
    force: bool = typer.Option(False, help="Reprocess even if the Wikipedia revision is unchanged."),
    images: bool = typer.Option(True, help="Process images."),
) -> None:
    """Fetch, screen, rewrite, fact-check and decide every article in a pack."""
    pack = load_pack(pack_path)
    tier = load_tier(pack.tier)
    llm = get_llm()
    calibrating = _calibrating(pack.tier)
    titles = [only] if only else pack.articles[: limit or None]
    results = []
    for n, title in enumerate(titles, 1):
        typer.echo(f"[{n}/{len(titles)}] {title}")
        try:
            r = process_article(llm, title, pack, tier, calibrating, force=force, with_images=images)
        except Exception as exc:  # noqa: BLE001 - keep going, report at the end
            r = {"title": title, "status": "error", "why": str(exc)[:300]}
        typer.echo(f"    -> {r['status']}{(' — ' + r['why']) if r.get('why') else ''}")
        results.append(r)
    if pack.status == "draft":
        set_pack_status(pack, "in-review")
    _write_report(pack, results, llm)


def _write_report(pack, results: list[dict], llm) -> None:
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    counts = Counter(r["status"] for r in results)
    lines = [
        f"# Topic pack: {pack.title}",
        "",
        f"Model: `{getattr(llm, 'model', '?')}` · LLM calls: {getattr(llm, 'calls', '?')}",
        "",
        "| Result | Count |", "| --- | --- |",
        *[f"| {k} | {v} |" for k, v in sorted(counts.items())],
        "",
        "## Needs your review",
        "",
    ]
    pending = [r for r in results if r["status"] == "pending"]
    lines += [f"- [ ] **{r['title']}** (`{r.get('slug', '')}`): {r.get('why', '')}" for r in pending] or ["Nothing escalated."]
    other = [r for r in results if r["status"] in ("missing", "error", "excluded")]
    if other:
        lines += ["", "## Skipped", ""] + [f"- {r['title']}: {r['status']} {r.get('why', '')}" for r in other]
    lines += [
        "",
        "## How to review",
        "",
        "1. Check out this branch, then run `streamlit run pipeline/review/app.py`.",
        "2. Approve, edit or reject each escalated article; commit and push.",
        f"3. Run `iris publish-pack pipeline/packs/{pack.pack}.yaml`, commit, push, then merge this pull request.",
    ]
    out = REPORTS_DIR / f"{pack.pack}.md"
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    typer.echo(f"Report written to {out}")


@app.command()
def status() -> None:
    """Show each pack and how many of its articles are decided."""
    articles = store.all_articles()
    for pack in all_packs():
        mine = [a for a in articles if pack.pack in a.get("packs", [])]
        c = Counter(a["review"]["decision"] for a in mine)
        typer.echo(
            f"{pack.pack:32} {pack.status:10} articles={len(pack.articles):3} processed={len(mine):3} "
            + " ".join(f"{k}={v}" for k, v in sorted(c.items()))
        )


@app.command("publish-pack")
def publish_pack(pack_path: str) -> None:
    """Mark a pack published once every article has a decision."""
    pack = load_pack(pack_path)
    articles = [a for a in store.all_articles() if pack.pack in a.get("packs", [])]
    undecided = [a["title"] for a in articles if a["review"]["decision"] not in DECIDED]
    if not articles:
        typer.secho("No processed articles for this pack yet. Run run-pack first.", fg="red")
        raise typer.Exit(1)
    if undecided:
        typer.secho("Still waiting for review: " + ", ".join(undecided), fg="red")
        raise typer.Exit(1)
    live = sum(1 for a in articles if a["review"]["decision"] in APPROVED)
    set_pack_status(pack, "published", published_on=date.today().isoformat())
    typer.secho(f"Published '{pack.title}' with {live} articles. Commit and merge to deploy.", fg="green")


@app.command()
def refresh() -> None:
    """Reprocess articles in published packs whose Wikipedia revision changed."""
    articles = store.all_articles()
    published = {p.pack: p for p in all_packs() if p.status == "published"}
    llm = get_llm()
    changed = 0
    for wiki_name in ("simple", "en"):
        mine = [a for a in articles if a["source"]["wiki"] == wiki_name and set(a["packs"]) & set(published)
                and a["review"]["decision"] != "excluded"]
        revs = wiki.current_revisions([a["source"]["title"] for a in mine], wiki_name)
        for a in mine:
            rev = revs.get(a["source"]["title"])
            if rev and rev != a["source"]["revision"]:
                pack = published[sorted(set(a["packs"]) & set(published))[0]]
                tier = load_tier(pack.tier)
                typer.echo(f"changed: {a['title']}")
                previous = dict(a)
                r = process_article(llm, a["aliases"][0] if a.get("aliases") else a["title"], pack, tier,
                                    calibrating=False, force=True)
                changed += 1
                # Keep the approved version live until the new one is reviewed.
                if r["status"] == "pending" and previous["review"]["decision"] in APPROVED:
                    new = store.load(a["slug"])
                    new["previous_approved"] = {k: previous[k] for k in ("summary", "sections", "glossary", "images", "source")}
                    store.save(new)
    typer.echo(f"{changed} article(s) changed.")


def _suggest_titles(topic: str) -> list[str]:
    llm = get_llm()
    out = llm.json(load_prompt("suggest", topic=topic), f"Topic: {topic}")
    titles = [t.strip() for t in out.get("titles", []) if isinstance(t, str) and t.strip()]
    found = wiki.titles_exist(titles) if titles else {}
    real: list[str] = []
    for t in titles:
        resolved = found.get(t)
        if resolved and resolved not in real:
            real.append(resolved)
    return real[:50]


@app.command("prepare-pack")
def prepare_pack(
    name_or_topic: str,
    github_output: Optional[str] = typer.Option(None, envvar="GITHUB_OUTPUT", help="Where to write slug/path for Actions."),
) -> None:
    """Use an existing pack, or create a new draft pack for a topic written in plain words."""
    slug = slugify(name_or_topic)
    path = PACKS_DIR / f"{slug}.yaml"
    if path.exists():
        typer.echo(f"Using existing pack {path.name}")
    else:
        titles = _suggest_titles(name_or_topic)
        if not titles:
            typer.secho(f"Could not find Wikipedia articles for '{name_or_topic}'. Try different words.", fg="red")
            raise typer.Exit(1)
        title = name_or_topic.strip()
        title = title[:1].upper() + title[1:]
        lines = [
            f"# Topic pack: {title}",
            f"# Created from a topic typed into the workflow on {date.today().isoformat()}.",
            "# Titles were suggested by the LLM and checked to exist on Wikipedia.",
            "# Trim anything you don't want before publishing.",
            f"pack: {slug}",
            f'title: "{title.replace(chr(34), chr(39))}"',
            "tier: age8",
            "status: draft            # draft -> in-review -> published",
            "iris_pose: curious",
            "articles:",
            *[f'  - "{t.replace(chr(34), chr(39))}"' for t in titles],
        ]
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        typer.echo(f"Created {path.name} with {len(titles)} articles")
    if github_output:
        with open(github_output, "a", encoding="utf-8") as fh:
            fh.write(f"slug={slug}\npath=pipeline/packs/{slug}.yaml\n")


@app.command()
def suggest(topic: str) -> None:
    """Ask the LLM for article titles for a new pack; checks they exist."""
    llm = get_llm()
    out = llm.json(load_prompt("suggest", topic=topic), f"Topic: {topic}")
    titles = [t for t in out.get("titles", []) if isinstance(t, str)]
    found = wiki.titles_exist(titles) if titles else {}
    typer.echo("articles:")
    for t in titles:
        real = found.get(t)
        if real:
            typer.echo(f'  - "{real}"')
        else:
            typer.echo(f'  # not found: "{t}"')


if __name__ == "__main__":
    app()

"""Command line: iris check-pack | run-pack | status | publish-pack | refresh | suggest."""

from __future__ import annotations

import json
import re
from collections import Counter
from datetime import date
from pathlib import Path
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
    pack_paths: list[str] = typer.Argument(..., help="One or more pack files."),
    limit: Optional[int] = typer.Option(None, help="Process at most N new articles, shared evenly between the packs."),
    only: Optional[str] = typer.Option(None, help="Process a single title (first pack only)."),
    force: bool = typer.Option(False, help="Reprocess even if the Wikipedia revision is unchanged."),
    images: bool = typer.Option(True, help="Process images."),
    report_name: Optional[str] = typer.Option(None, help="Also write one combined report with this name."),
) -> None:
    """Fetch, screen, rewrite, fact-check and decide the articles in one or more packs."""
    packs = [load_pack(p) for p in pack_paths]
    llm = get_llm()
    plan = _plan(packs, limit, only)
    results: dict[str, list[dict]] = {p.pack: [] for p in packs}
    total = len(plan)
    for n, (pack, title) in enumerate(plan, 1):
        tier = load_tier(pack.tier)
        typer.echo(f"[{n}/{total}] {pack.pack}: {title}")
        try:
            r = process_article(llm, title, pack, tier, _calibrating(pack.tier), force=force, with_images=images)
        except Exception as exc:  # noqa: BLE001 - keep going, report at the end
            r = {"title": title, "status": "error", "why": str(exc)[:300]}
        typer.echo(f"    -> {r['status']}{(' — ' + r['why']) if r.get('why') else ''}")
        results[pack.pack].append(r)
    reports = []
    for pack in packs:
        if pack.status == "draft" and results[pack.pack]:
            set_pack_status(pack, "in-review")
        reports.append(_write_report(pack, results[pack.pack], llm))
    if report_name:
        out = REPORTS_DIR / f"{report_name}.md"
        out.write_text("\n\n---\n\n".join(r.read_text(encoding="utf-8") for r in reports), encoding="utf-8")
        typer.echo(f"Combined report written to {out}")


def _done_in_pack(title: str, pack) -> bool:
    a = store.find_by_title(title)
    return bool(a and pack.pack in a.get("packs", []))


def _plan(packs: list, limit: Optional[int], only: Optional[str]) -> list[tuple]:
    """Which (pack, title) pairs to process. With a limit, only titles not processed yet count, and they're
    taken in turn from each pack so every topic gets its share."""
    if only:
        return [(packs[0], only)]
    if not limit:
        return [(p, t) for p in packs for t in p.articles]
    queues = [[t for t in p.articles if not _done_in_pack(t, p)] for p in packs]
    plan: list[tuple] = []
    while len(plan) < limit and any(queues):
        for pack, queue in zip(packs, queues):
            if queue and len(plan) < limit:
                plan.append((pack, queue.pop(0)))
    return plan


def _write_report(pack, results: list[dict], llm) -> Path:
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
        "1. Use the **Review checklist** comment below: untick any article to leave out "
        "(comment `/check all` or `/uncheck all` to flip every box).",
        "2. For wording changes, edit the article files on this branch (or use the review app).",
        "3. Merge. Ticked articles are approved, unticked ones left out, and the pack goes live.",
    ]
    out = REPORTS_DIR / f"{pack.pack}.md"
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    typer.echo(f"Report written to {out}")
    return out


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


def _packs_touched(files: list[str]) -> set[str]:
    """Pack ids for changed pack files, and for the packs of changed article files."""
    ids: set[str] = set()
    for f in files:
        p = Path(f)
        if p.suffix == ".yaml" and p.parent.name == "packs":
            ids.add(p.stem)
        elif p.suffix == ".json" and p.parent.name == "articles":
            local = store.path_for(p.stem)
            if local.exists():
                ids.update(json.loads(local.read_text(encoding="utf-8")).get("packs", []))
    return ids


@app.command("packs-touched")
def packs_touched(files: list[str] = typer.Argument(None)) -> None:
    """Print the pack files touched by these changed files (one per line)."""
    for pid in sorted(_packs_touched(files or [])):
        if (PACKS_DIR / f"{pid}.yaml").exists():
            typer.echo(f"pipeline/packs/{pid}.yaml")


@app.command("publish-ready")
def publish_ready(
    changed_files: list[str] = typer.Argument(None, help="Files changed by a merged pull request (pack and article files)."),
) -> None:
    """Publish every pack touched by these files that is fully reviewed: nothing waiting, at least one approved.
    Run automatically when a pull request is merged."""
    ids = _packs_touched(changed_files or [])
    articles = store.all_articles()
    for pack in all_packs():
        if pack.pack not in ids or pack.status == "published":
            continue
        mine = [a for a in articles if pack.pack in a.get("packs", [])]
        waiting = [a["title"] for a in mine if a["review"]["decision"] not in DECIDED]
        live = sum(1 for a in mine if a["review"]["decision"] in APPROVED)
        if waiting:
            typer.echo(f"{pack.pack}: not published, still waiting for review: {', '.join(waiting)}")
        elif not live:
            typer.echo(f"{pack.pack}: not published, no approved articles yet")
        else:
            set_pack_status(pack, "published", published_on=date.today().isoformat())
            typer.echo(f"{pack.pack}: published with {live} articles")


@app.command("review-comment")
def review_comment(
    pack_paths: list[str] = typer.Argument(..., help="The pack files in this pull request."),
    out: str = typer.Option("review-comment.md", help="Where to write the comment."),
    previous: Optional[str] = typer.Option(None, help="The current comment, to keep boxes you unticked."),
    link_base: str = typer.Option("", help="Link articles to their files, e.g. https://github.com/o/r/blob/branch"),
) -> None:
    """Write the review checklist comment for a pull request."""
    from .review_actions import build_review_comment

    packs = [load_pack(p) for p in pack_paths]
    prev = Path(previous).read_text(encoding="utf-8") if previous and Path(previous).exists() else ""
    body = build_review_comment([p.pack for p in packs], {p.pack: p.title for p in packs}, prev, link_base)
    Path(out).write_text(body, encoding="utf-8")
    typer.echo(f"Wrote {out}")


@app.command("apply-review")
def apply_review_cmd(
    comment_file: str,
    by: str = typer.Option("pull request", help="Recorded as the reviewer."),
) -> None:
    """Apply a review checklist: ticked articles approved, unticked left out. Prints the changed article files."""
    from .review_actions import apply_review, parse_review

    decisions = parse_review(Path(comment_file).read_text(encoding="utf-8"))
    for slug in apply_review(decisions, by):
        typer.echo(f"content/articles/{slug}.json")


@app.command("approve-pack")
def approve_pack(
    pack_path: str,
    fixes: bool = typer.Option(True, help="Apply the fact checker's suggested fixes first."),
    skip_people: bool = typer.Option(False, help="Leave articles with photos of real people for a person to check."),
    publish: bool = typer.Option(False, help="Also mark the pack published when nothing is left waiting."),
    dry_run: bool = typer.Option(False, help="Only list what would be approved."),
) -> None:
    """Approve every article waiting in a pack (after applying suggested fixes)."""
    import getpass

    from .review_actions import approve, waiting_in_pack

    pack = load_pack(pack_path)
    waiting = waiting_in_pack(pack.pack)
    if skip_people:
        waiting = [a for a in waiting if not any("photo" in r for r in a["review"].get("reasons", []))]
    if not waiting:
        typer.echo("Nothing waiting.")
    for a in waiting:
        if dry_run:
            typer.echo(f"would approve {a['title']}  ({'; '.join(a['review'].get('reasons', []))})")
            continue
        n = approve(a, by=getpass.getuser(), notes="approved in bulk", with_fixes=fixes)
        typer.echo(f"approved {a['title']}" + (f" ({n} fix{'es' if n != 1 else ''} applied)" if n else ""))
    if publish and not dry_run:
        publish_pack(pack_path)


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


def split_topics(text: str, llm=None) -> list[str]:
    """Several topics typed at once ("volcanoes, solar system, and Beethoven") become a list.
    Without a comma or semicolon it's one topic, so names like "Dungeons and Dragons" stay whole."""
    text = text.strip()
    if not re.search(r"[,;]", text):
        return [text]
    topics: list[str] = []
    try:
        out = (llm or get_llm()).json(load_prompt("split"), f"Typed: {text}")
        topics = [str(t).strip() for t in out.get("topics", []) if str(t).strip()]
    except Exception:  # noqa: BLE001 - fall back to the simple rule below
        topics = []
    if not topics:
        topics = [re.sub(r"^(and|&)\s+", "", p.strip(), flags=re.I) for p in re.split(r"[,;]", text)]
    seen: list[str] = []
    for t in topics:
        if t and slugify(t) not in [slugify(x) for x in seen]:
            seen.append(t)
    return seen[:6] or [text]


def _existing_pack_for(topic: str) -> Optional[Path]:
    """An existing pack this topic already covers: same name, or every word of the topic is in the pack's name
    ("Beethoven" -> beethoven-and-piano)."""
    slug = slugify(topic)
    exact = PACKS_DIR / f"{slug}.yaml"
    if exact.exists():
        return exact
    words = set(slug.split("-")) - {"and", "the", "of", "a"}
    if not words:
        return None
    for p in sorted(PACKS_DIR.glob("*.yaml")):
        if words <= set(p.stem.split("-")):
            return p
    return None


def _create_pack(topic: str) -> Optional[Path]:
    slug = slugify(topic)
    titles = _suggest_titles(topic)
    if not titles:
        return None
    title = topic.strip()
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
    path = PACKS_DIR / f"{slug}.yaml"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


@app.command("prepare-pack")
def prepare_pack(
    name_or_topics: str,
    github_output: Optional[str] = typer.Option(None, envvar="GITHUB_OUTPUT", help="Where to write the results for Actions."),
) -> None:
    """Find or create packs for what was typed: a pack name, one topic, or several topics separated by commas.
    Each topic gets its own pack; topics an existing pack already covers reuse it."""
    whole = PACKS_DIR / f"{slugify(name_or_topics)}.yaml"
    topics = [name_or_topics.strip()] if whole.exists() else split_topics(name_or_topics)
    paths: list[Path] = []
    for topic in topics:
        path = _existing_pack_for(topic)
        if path:
            typer.echo(f"'{topic}': using existing pack {path.name}")
        else:
            path = _create_pack(topic)
            if not path:
                typer.secho(f"'{topic}': could not find Wikipedia articles. Try different words.", fg="red")
                continue
            typer.echo(f"'{topic}': created {path.name} with {len(load_pack(str(path)).articles)} articles")
        if path not in paths:
            paths.append(path)
    if not paths:
        raise typer.Exit(1)
    run_slug = paths[0].stem if len(paths) == 1 else slugify(name_or_topics)[:60].strip("-")
    if github_output:
        with open(github_output, "a", encoding="utf-8") as fh:
            fh.write(f"slug={run_slug}\n")
            fh.write("paths=" + " ".join(f"pipeline/packs/{p.name}" for p in paths) + "\n")
            fh.write("topics=" + json.dumps(topics) + "\n")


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

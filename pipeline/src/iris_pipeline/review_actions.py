"""Shared by the review tool and `iris approve-pack`: apply the fact checker's suggested fixes, approve in bulk."""

from __future__ import annotations

import re
from datetime import datetime, timezone

from . import store
from .clean import strip_links


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _replace_sentence(paragraph: str, claim: str, fix: str) -> str | None:
    """Swap `claim` for `fix` (or remove it) in a paragraph. Works on the text with links when the sentence
    is there verbatim; otherwise on the plain text (that paragraph then loses its links)."""
    claim = claim.strip()
    for text in (paragraph, strip_links(paragraph)):
        if claim and claim in text:
            out = text.replace(claim, fix.strip(), 1)
            return re.sub(r"\s{2,}", " ", out).strip()
    return None


def apply_fixes(kid: dict, issues: list[dict]) -> tuple[dict, list[dict], list[dict]]:
    """Returns (article, applied, not_applied). An issue is applied when it has a "fix" key (empty = remove)
    and its sentence is found."""
    applied, left = [], []
    for issue in issues:
        if "fix" not in issue or not str(issue.get("claim", "")).strip():
            left.append(issue)
            continue
        done = False
        for s in kid.get("sections", []):
            for i, p in enumerate(s["paragraphs"]):
                new = _replace_sentence(p, str(issue["claim"]), str(issue.get("fix") or ""))
                if new is not None:
                    s["paragraphs"][i] = new
                    done = True
                    break
            if done:
                break
        if not done and str(issue["claim"]).strip() in kid.get("summary", ""):
            kid["summary"] = kid["summary"].replace(str(issue["claim"]).strip(), str(issue.get("fix") or "")).strip()
            done = True
        (applied if done else left).append(issue)
    for s in kid.get("sections", []):
        s["paragraphs"] = [p for p in s["paragraphs"] if p.strip()]
    kid["sections"] = [s for s in kid.get("sections", []) if s["paragraphs"]]
    return kid, applied, left


def accept_fixes(article: dict) -> int:
    """Apply any remaining suggested fixes stored on an article. Returns how many were applied."""
    checks = article.setdefault("checks", {})
    article, applied, left = apply_fixes(article, list(checks.get("factcheck_issues", [])))
    checks["factcheck_issues"] = left
    checks["fixes_applied"] = checks.get("fixes_applied", []) + applied
    return len(applied)


def approve(article: dict, by: str, notes: str = "", with_fixes: bool = True) -> int:
    fixed = accept_fixes(article) if with_fixes else 0
    article.pop("previous_approved", None)
    article["review"].update({"decision": "approved", "by": by, "at": _now(), "notes": notes})
    store.save(article)
    return fixed


def waiting_in_pack(pack_id: str) -> list[dict]:
    return [a for a in store.all_articles() if pack_id in a.get("packs", []) and a["review"]["decision"] == "pending"]


# ---- Review checklist comment on the pull request ------------------------------------------------
# One line per waiting article: ticked = include, unticked = leave out. Applied when the pull request is merged.
MARKER = "<!-- kidznook-review -->"
_LINE = re.compile(r"^\s*- \[( |x|X)\] .*?\(`([a-z0-9-]+)`\)", re.M)


def _short_reasons(article: dict) -> str:
    return "; ".join(describe_reasons(article, skip_routine=True))


def describe_reasons(article: dict, skip_routine: bool = False) -> list[str]:
    """The article's review reasons, with the long sentence quoted so it can be found."""
    out = []
    for r in article["review"].get("reasons", []):
        if skip_routine and (r.startswith("calibration") or r.startswith("random sample")):
            continue
        if r.startswith("a sentence has") and '"' not in r:
            # Older articles: name the sentence so it can be found.
            from .rewrite import readability

            longest = readability(article).get("longest_sentence", "")
            words = longest.split()
            r += f': "{" ".join(words[:12])}{" …" if len(words) > 12 else ""}"'
        out.append(r)
    fixed = len(article.get("checks", {}).get("fixes_applied", []))
    if fixed and skip_routine:
        out.append(f"{fixed} fact fix{'es' if fixed != 1 else ''} applied")
    return out


def parse_review(body: str) -> dict[str, bool]:
    """slug -> include? from a review comment."""
    return {m.group(2): m.group(1).lower() == "x" for m in _LINE.finditer(body or "")}


def build_review_comment(pack_ids: list[str], titles: dict[str, str], previous: str = "", link_base: str = "") -> str:
    """Markdown for the checklist. Keeps any boxes already unticked in `previous`."""
    keep = parse_review(previous)
    articles = store.all_articles()
    lines = [MARKER, "## Review checklist", "",
             "Untick any article you want to leave out. When you merge this pull request, ticked articles are approved "
             "(with the fact checker's fixes), unticked ones are left out, and each pack goes live once nothing in it "
             "is waiting. For wording changes, edit the article files on this branch.", ""]
    total = 0
    for pid in pack_ids:
        waiting = sorted((a for a in articles if pid in a.get("packs", []) and a["review"]["decision"] == "pending"),
                         key=lambda a: a["title"].lower())
        decided = sum(1 for a in articles if pid in a.get("packs", []) and a["review"]["decision"] != "pending")
        lines.append(f"### {titles.get(pid, pid)} — {len(waiting)} waiting" + (f", {decided} already decided" if decided else ""))
        lines.append("")
        for a in waiting:
            box = "x" if keep.get(a["slug"], True) else " "
            name = f"[{a['title']}]({link_base}/content/articles/{a['slug']}.json)" if link_base else a["title"]
            why = _short_reasons(a)
            lines.append(f"- [{box}] **{name}** (`{a['slug']}`)" + (f" — {why}" if why else ""))
            total += 1
        if not waiting:
            lines.append("_Nothing waiting._")
        lines.append("")
    body = "\n".join(lines)
    if len(body) > 60000:  # GitHub's comment limit is 65,536 characters
        body = body[:60000].rsplit("\n", 1)[0] + "\n\n_List cut short (too long for one comment); the rest stay waiting._\n"
    return body


def apply_review(decisions: dict[str, bool], by: str) -> list[str]:
    """Approve ticked and reject unticked articles that are still waiting. Returns the slugs changed."""
    changed = []
    for slug, include in decisions.items():
        a = store.load(slug)
        if not a or a["review"]["decision"] != "pending":
            continue
        if include:
            approve(a, by=by, notes="approved from the pull request checklist")
        else:
            a["review"].update({"decision": "rejected", "by": by, "at": _now(), "notes": "left out from the pull request checklist"})
            store.save(a)
        changed.append(slug)
    return changed

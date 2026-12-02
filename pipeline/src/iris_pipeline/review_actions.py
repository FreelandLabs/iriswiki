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

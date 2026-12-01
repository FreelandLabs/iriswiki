"""Article files in content/articles/<slug>.json. Git history is the audit log."""

from __future__ import annotations

import json
from pathlib import Path

from .config import ARTICLES_DIR

APPROVED = ("approved", "auto-approved")
DECIDED = ("approved", "auto-approved", "rejected", "excluded")


def path_for(slug: str) -> Path:
    return ARTICLES_DIR / f"{slug}.json"


def load(slug: str) -> dict | None:
    p = path_for(slug)
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def save(article: dict) -> Path:
    ARTICLES_DIR.mkdir(parents=True, exist_ok=True)
    p = path_for(article["slug"])
    p.write_text(json.dumps(article, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return p


def all_articles() -> list[dict]:
    if not ARTICLES_DIR.exists():
        return []
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(ARTICLES_DIR.glob("*.json"))]


def find_by_title(title: str) -> dict | None:
    low = title.lower()
    for a in all_articles():
        names = [a.get("title", ""), *a.get("aliases", [])]
        if any(n.lower() == low for n in names):
            return a
    return None

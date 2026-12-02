"""Paths, tier rules and topic-pack files."""

from __future__ import annotations

import os
import re
import unicodedata
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field

PIPELINE_DIR = Path(__file__).resolve().parents[2]
ROOT = Path(os.environ.get("IRIS_ROOT", PIPELINE_DIR.parent))
CONTENT_DIR = Path(os.environ.get("IRIS_CONTENT_DIR", ROOT / "content"))
ARTICLES_DIR = CONTENT_DIR / "articles"
IMAGES_DIR = CONTENT_DIR / "images"
REPORTS_DIR = CONTENT_DIR / "reports"
PACKS_DIR = Path(os.environ.get("IRIS_PACKS_DIR", PIPELINE_DIR / "packs"))
TIERS_DIR = PIPELINE_DIR / "tiers"
PROMPTS_DIR = PIPELINE_DIR / "prompts"

CATEGORIES = ("violence", "sexual", "drugs", "self_harm", "scary", "hate", "profanity")
# Categories that a pack override can never loosen.
HARD_ZERO = ("sexual", "self_harm")


class ReadingLevel(BaseModel):
    fk_grade_max: float = 4.5
    fk_grade_min: float = 1.0
    max_sentence_words: int = 20


class Length(BaseModel):
    min_paragraphs: int = 3
    min_words: int = 120
    max_sections: int = 6


class ImageRules(BaseModel):
    max: int = 6
    allowed_licenses: list[str] = Field(default_factory=lambda: ["public domain", "cc0", "cc by", "cc by-sa"])
    escalate_people: bool = True


class ReviewRules(BaseModel):
    calibration_packs: int = 3
    sample_rate: float = 0.10


class Tier(BaseModel):
    tier: str
    label: str = ""
    reading_level: ReadingLevel = ReadingLevel()
    length: Length = Length()
    classifier_limits: dict[str, int]
    excluded_categories: list[str] = []
    rewrite_required_categories: list[str] = []
    drop_sections: list[str] = []
    keyword_cut: list[str] = []
    images: ImageRules = ImageRules()
    review: ReviewRules = ReviewRules()


class PackOverrides(BaseModel):
    classifier_limits: dict[str, int] = {}


class Pack(BaseModel):
    pack: str
    title: str
    tier: str = "age8"
    status: Literal["draft", "in-review", "published"] = "draft"
    iris_pose: str = "hello"
    cover: str | None = None  # article title whose picture goes on the topic tile
    published_on: str | None = None
    articles: list[str]
    exclude_titles: list[str] = []
    watch: list[str] = []
    later: list[str] = []
    overrides: PackOverrides = PackOverrides()
    path: Path | None = None


def load_tier(name: str) -> Tier:
    data = yaml.safe_load((TIERS_DIR / f"{name}.yaml").read_text(encoding="utf-8"))
    return Tier(**data)


def load_pack(path: str | Path) -> Pack:
    p = Path(path)
    if not p.exists() and not p.suffix:
        p = PACKS_DIR / f"{p.name}.yaml"
    data = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    pack = Pack(**data)
    pack.path = p
    return pack


def all_packs() -> list[Pack]:
    return [load_pack(p) for p in sorted(PACKS_DIR.glob("*.yaml"))]


def effective_limits(tier: Tier, pack: Pack | None) -> dict[str, int]:
    limits = dict(tier.classifier_limits)
    if pack:
        for key, value in pack.overrides.classifier_limits.items():
            if key in HARD_ZERO:
                continue  # never loosened
            if key in limits:
                limits[key] = max(0, min(int(value), 2))  # never above 2
    for key in HARD_ZERO:
        limits[key] = 0
    return limits


def set_pack_status(pack: Pack, status: str, published_on: str | None = None) -> None:
    """Edit the status line in place so comments in the YAML file survive."""
    assert pack.path is not None
    text = pack.path.read_text(encoding="utf-8")
    text, n = re.subn(r"(?m)^status:\s*\S+", f"status: {status}", text, count=1)
    if n == 0:
        text = text.replace("\narticles:", f"\nstatus: {status}\narticles:", 1)
    if published_on:
        if re.search(r"(?m)^published_on:", text):
            text = re.sub(r"(?m)^published_on:.*$", f'published_on: "{published_on}"', text, count=1)
        else:
            text = re.sub(r"(?m)^(status:.*)$", rf'\1\npublished_on: "{published_on}"', text, count=1)
    pack.path.write_text(text, encoding="utf-8")


def slugify(title: str) -> str:
    text = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode()
    text = re.sub(r"[^a-zA-Z0-9]+", "-", text).strip("-").lower()
    return text or "article"


def load_prompt(name: str, **values: object) -> str:
    text = (PROMPTS_DIR / f"{name}.md").read_text(encoding="utf-8")
    for key, value in values.items():
        text = text.replace("{" + key + "}", str(value))
    return text

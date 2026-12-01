"""Image licensing, resizing and safety checks."""

from __future__ import annotations

import hashlib
import io
from dataclasses import dataclass

from PIL import Image

from . import wiki
from .clean import ImageCandidate
from .config import IMAGES_DIR, Tier, load_prompt

SIZES = (640, 320)


def license_ok(license_name: str, allowed: list[str]) -> bool:
    name = license_name.lower().replace("-", " ").strip()
    if not name:
        return False
    if "nc" in name.split() or "nd" in name.split() or "non commercial" in name or "fair use" in name:
        return False
    allowed_norm = [a.lower().replace("-", " ") for a in allowed]
    return any(name.startswith(a) for a in allowed_norm)


@dataclass
class ImageResult:
    kept: list[dict]
    dropped: list[dict]
    people: int


def process_images(llm, title: str, candidates: list[ImageCandidate], tier: Tier) -> ImageResult:
    kept: list[dict] = []
    dropped: list[dict] = []
    people = 0
    infos = wiki.image_info([c.file for c in candidates[: tier.images.max * 3]])
    IMAGES_DIR.mkdir(parents=True, exist_ok=True)

    for cand in candidates:
        if len(kept) >= tier.images.max:
            break
        info = infos.get(cand.file)
        if info is None:
            continue
        if not license_ok(info.license, tier.images.allowed_licenses):
            dropped.append({"file": cand.file, "why": f"license '{info.license or 'unknown'}' not allowed"})
            continue
        try:
            raw = wiki.download(info.thumb_url)
            img = Image.open(io.BytesIO(raw)).convert("RGB")
        except Exception as exc:  # noqa: BLE001 - a broken image is just skipped
            dropped.append({"file": cand.file, "why": f"download failed: {exc}"})
            continue

        digest = hashlib.sha256(raw).hexdigest()[:16]
        files = {}
        preview = b""
        for width in SIZES:
            copy = img.copy()
            copy.thumbnail((width, width * 2))
            buf = io.BytesIO()
            copy.save(buf, "WEBP", quality=78, method=6)
            name = f"{digest}-{width}.webp"
            (IMAGES_DIR / name).write_bytes(buf.getvalue())
            files[str(width)] = name
            if width == 640:
                preview = buf.getvalue()
                size = copy.size

        verdict = llm.json(load_prompt("image", title=title, caption=cand.caption or "none"), "Check this picture.",
                           image=preview, media_type="image/webp", max_tokens=500)
        if not verdict.get("safe", False):
            dropped.append({"file": cand.file, "why": f"image check: {verdict.get('reasons') or 'not safe'}"})
            continue
        has_person = bool(verdict.get("has_person"))
        people += int(has_person)
        kept.append({
            "files": files,
            "width": size[0],
            "height": size[1],
            "alt": str(verdict.get("alt", "")).strip() or title,
            "caption": str(verdict.get("caption", "")).strip(),
            "has_person": has_person,
            "credit": f"{info.artist}, {info.license}",
            "source_file": info.file,
            "source_url": info.description_url,
            "keep": True,
        })
    return ImageResult(kept=kept, dropped=dropped, people=people)

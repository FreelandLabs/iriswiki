"""A small wrapper around the LLM, plus an offline fake for tests and dry runs."""

from __future__ import annotations

import base64
import json
import os
import re
from typing import Any

from .config import CATEGORIES


def _extract_json(text: str) -> dict[str, Any]:
    text = text.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, re.S)
    if fence:
        text = fence.group(1)
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        raise ValueError("No JSON object in model output")
    try:
        return json.loads(text[start : end + 1])
    except json.JSONDecodeError:
        # Small slips (an unescaped quote, a trailing comma) are common in long answers; repair them.
        from json_repair import repair_json

        fixed = repair_json(text[start:], return_objects=True)
        if isinstance(fixed, dict) and fixed:
            return fixed
        raise


class LLM:
    """Calls Anthropic's Messages API and returns parsed JSON."""

    def __init__(self, model: str | None = None) -> None:
        import anthropic

        self.client = anthropic.Anthropic()
        self.model = model or os.environ.get("IRIS_LLM_MODEL", "claude-haiku-5-5")
        self.calls = 0

    def json(self, system: str, user: str, image: bytes | None = None, media_type: str = "image/webp",
             max_tokens: int = 4000) -> dict[str, Any]:
        content: list[dict[str, Any]] = []
        if image is not None:
            content.append({"type": "image", "source": {"type": "base64", "media_type": media_type,
                                                        "data": base64.b64encode(image).decode()}})
        content.append({"type": "text", "text": user})
        last_error: Exception | None = None
        budget = max_tokens
        for _ in range(3):
            self.calls += 1
            msg = self.client.messages.create(
                model=self.model, max_tokens=budget, system=system,
                messages=[{"role": "user", "content": content}],
            )
            text = "".join(getattr(b, "text", "") for b in msg.content)
            if getattr(msg, "stop_reason", "") == "max_tokens":
                # The answer was cut off, so it can't be complete JSON. Try again with more room.
                last_error = ValueError(f"answer cut off at {budget} tokens")
                budget = min(budget * 2, 16000)
                continue
            try:
                return _extract_json(text)
            except (ValueError, json.JSONDecodeError) as exc:
                last_error = exc
                content[-1] = {"type": "text", "text": user + "\n\nYour last answer was not valid JSON "
                               f"({exc}). Return ONLY valid JSON, with any double quotes inside text escaped as \\\"."}
        raise RuntimeError(f"Model did not return JSON: {last_error}")


class FakeLLM:
    """Offline stand-in. Keyword screening only; rewrite = lightly trimmed source. Never publish with it."""

    WORDS = {
        "violence": ["kill", "killed", "murder", "blood", "war", "battle", "weapon", "attack", "stab", "shot"],
        "scary": ["demon", "devil", "corpse", "ghost", "horror", "terrif", "hell"],
        "drugs": ["alcohol", "drunk", "cocaine", "heroin", "drug", "tobacco", "smok"],
        "sexual": ["sex", "rape", "erotic", "nude"],
        "self_harm": ["suicide", "self-harm"],
        "hate": ["nazi", "slur"],
        "profanity": ["damn", "hell"],
    }

    def __init__(self) -> None:
        self.model = "fake"
        self.calls = 0

    def json(self, system: str, user: str, image: bytes | None = None, media_type: str = "", max_tokens: int = 0):
        self.calls += 1
        if "Score EVERY numbered paragraph" in system:
            paras = re.findall(r"^\[(\d+)\] (.*)$", user, re.M)
            scores = []
            for i, text in paras:
                low = text.lower()
                row = {c: 0 for c in CATEGORIES}
                for cat, words in self.WORDS.items():
                    hits = sum(low.count(w) for w in words)
                    row[cat] = 0 if hits == 0 else (1 if hits == 1 else 2)
                row["i"] = int(i)
                row["why"] = "keyword match" if any(row[c] for c in CATEGORIES) else ""
                scores.append(row)
            return {"scores": scores}
        if "rewrite encyclopedia articles" in system:
            data = json.loads(user.split("SOURCE JSON:", 1)[1])
            sections = []
            for s in data["sections"][:6]:
                paras = []
                for p in s["paragraphs"][:3]:
                    sentences = re.split(r"(?<=[.!?])\s+", p)
                    paras.append(" ".join(sentences[:3]))
                sections.append({"heading": s["heading"], "paragraphs": paras})
            first = sections[0]["paragraphs"][0] if sections and sections[0]["paragraphs"] else data["title"]
            return {"summary": re.split(r"(?<=[.!?])\s+", first)[0], "sections": sections, "glossary": []}
        if "fact checker" in system:
            return {"issues": []}
        if "check pictures" in system:
            return {"safe": True, "has_person": False, "reasons": "", "alt": "A picture for this article.",
                    "caption": ""}
        if "Suggest English Wikipedia article titles" in system:
            return {"titles": []}
        return {}


def get_llm() -> LLM | FakeLLM:
    if os.environ.get("IRIS_LLM", "").lower() == "fake":
        return FakeLLM()
    return LLM()

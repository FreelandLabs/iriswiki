"""Polite access to Wikipedia and Wikimedia Commons."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field

import httpx
from tenacity import retry, retry_if_exception, stop_after_attempt, wait_exponential

from . import __version__

HOSTS = {"simple": "simple.wikipedia.org", "en": "en.wikipedia.org"}
COMMONS = "commons.wikimedia.org"


def user_agent() -> str:
    contact = os.environ.get("IRIS_CONTACT", "").strip()
    if not contact:
        raise RuntimeError(
            "Set IRIS_CONTACT (an email or URL). Wikimedia's User-Agent policy requires contact info."
        )
    return f"KidzNookBot/{__version__} (child-friendly reader; {contact}) httpx"


_client: httpx.Client | None = None


def client() -> httpx.Client:
    global _client
    if _client is None:
        _client = httpx.Client(
            headers={"User-Agent": user_agent(), "Accept-Encoding": "gzip"},
            timeout=httpx.Timeout(30.0),
            follow_redirects=True,
        )
    return _client


def _retryable(exc: BaseException) -> bool:
    if isinstance(exc, httpx.HTTPStatusError):
        return exc.response.status_code in (429, 500, 502, 503, 504)
    return isinstance(exc, httpx.TransportError)


@retry(retry=retry_if_exception(_retryable), wait=wait_exponential(multiplier=2, max=60), stop=stop_after_attempt(6))
def _get(url: str, params: dict | None = None) -> httpx.Response:
    resp = client().get(url, params=params)
    resp.raise_for_status()
    return resp


def api(host: str, **params: object) -> dict:
    query = {"format": "json", "formatversion": "2", "maxlag": "5", **params}
    return _get(f"https://{host}/w/api.php", params=query).json()


@dataclass
class Page:
    wiki: str
    title: str
    revision: int
    html: str
    categories: list[str] = field(default_factory=list)
    requested_title: str = ""
    canonical_title: str = ""  # the English Wikipedia article this page stands for

    @property
    def url(self) -> str:
        return f"https://{HOSTS[self.wiki]}/wiki/{self.title.replace(' ', '_')}"

    @property
    def history_url(self) -> str:
        return f"https://{HOSTS[self.wiki]}/w/index.php?title={self.title.replace(' ', '_')}&action=history"


def parse_page(wiki: str, title: str) -> Page | None:
    data = api(
        HOSTS[wiki],
        action="parse",
        page=title,
        prop="text|categories|revid|displaytitle",
        redirects="1",
        disableeditsection="1",
        disabletoc="1",
    )
    if "error" in data:
        return None
    p = data["parse"]
    cats = [c.get("category", "").replace("_", " ") for c in p.get("categories", []) if not c.get("hidden")]
    return Page(wiki=wiki, title=p["title"], revision=int(p["revid"]), html=p["text"], categories=cats,
                requested_title=title)


def _paragraph_count(html: str) -> int:
    return len(re.findall(r"<p[ >]", html))


def fetch_article(title: str) -> Page | None:
    """Prefer Simple English Wikipedia when it has its own article on the same topic; otherwise English.

    Simple English often redirects a narrower topic to a broader one (e.g. "Grand piano" -> "Piano").
    Following that would give the wrong article, so a Simple page is used only when it is not a redirect
    to a differently named page.
    """
    en = parse_page("en", title)
    target = en.title if en is not None else title
    simple = parse_page("simple", target)
    if (
        simple is not None
        and simple.title.casefold() == target.casefold()
        and _paragraph_count(simple.html) >= 3
    ):
        if en is not None:
            simple.categories = sorted(set(simple.categories) | set(en.categories))
        simple.requested_title = title
        simple.canonical_title = target
        return simple
    if en is not None:
        en.requested_title = title
        en.canonical_title = en.title
    return en


def titles_exist(titles: list[str], wiki: str = "en") -> dict[str, str | None]:
    """Map each title to its resolved title (after redirects), or None if missing."""
    out: dict[str, str | None] = {}
    for i in range(0, len(titles), 50):
        chunk = titles[i : i + 50]
        data = api(HOSTS[wiki], action="query", titles="|".join(chunk), redirects="1")
        q = data.get("query", {})
        norm = {n["from"]: n["to"] for n in q.get("normalized", [])}
        redir = {r["from"]: r["to"] for r in q.get("redirects", [])}
        pages = {p["title"]: p for p in q.get("pages", [])}
        for t in chunk:
            t2 = norm.get(t, t)
            t3 = redir.get(t2, t2)
            page = pages.get(t3)
            out[t] = None if page is None or page.get("missing") or page.get("invalid") else t3
    return out


def current_revisions(titles: list[str], wiki: str) -> dict[str, int]:
    out: dict[str, int] = {}
    for i in range(0, len(titles), 50):
        chunk = titles[i : i + 50]
        data = api(HOSTS[wiki], action="query", titles="|".join(chunk), prop="revisions", rvprop="ids")
        for p in data.get("query", {}).get("pages", []):
            revs = p.get("revisions") or []
            if revs:
                out[p["title"]] = int(revs[0]["revid"])
    return out


@dataclass
class ImageInfo:
    file: str
    license: str
    artist: str
    thumb_url: str
    description_url: str
    width: int
    height: int


def _strip_tags(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", text or "")).strip()


def image_info(files: list[str], width: int = 800) -> dict[str, ImageInfo]:
    out: dict[str, ImageInfo] = {}
    if not files:
        return out
    for i in range(0, len(files), 40):
        chunk = files[i : i + 40]
        data = api(
            COMMONS,
            action="query",
            titles="|".join(f if f.startswith("File:") else f"File:{f}" for f in chunk),
            prop="imageinfo",
            iiprop="url|extmetadata|size",
            iiurlwidth=str(width),
        )
        q = data.get("query", {})
        norm = {n["to"]: n["from"] for n in q.get("normalized", [])}
        for p in q.get("pages", []):
            infos = p.get("imageinfo") or []
            if not infos:
                continue
            ii = infos[0]
            meta = ii.get("extmetadata", {})
            name = norm.get(p["title"], p["title"])
            out[name.removeprefix("File:")] = ImageInfo(
                file=p["title"],
                license=_strip_tags(meta.get("LicenseShortName", {}).get("value", "")),
                artist=_strip_tags(meta.get("Artist", {}).get("value", "")) or "Unknown author",
                thumb_url=ii.get("thumburl") or ii.get("url", ""),
                description_url=ii.get("descriptionurl", ""),
                width=int(ii.get("thumbwidth") or ii.get("width") or 0),
                height=int(ii.get("thumbheight") or ii.get("height") or 0),
            )
    return out


def download(url: str) -> bytes:
    return _get(url).content

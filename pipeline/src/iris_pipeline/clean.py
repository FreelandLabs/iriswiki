"""Turn Wikipedia HTML into plain sections, paragraphs, internal links and image candidates."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from urllib.parse import unquote

from selectolax.lexbor import LexborHTMLParser as HTMLParser, LexborNode as Node

REMOVE_SELECTORS = [
    "style", "script", "table", "sup.reference", "sup.noprint", ".reference", ".mw-references-wrap",
    "ol.references", ".navbox", ".navbox-styles", ".vertical-navbox", ".hatnote", ".mw-editsection",
    ".metadata", ".ambox", ".sistersitebox", ".noprint", ".mw-empty-elt", ".shortdescription",
    ".mw-kartographer-maplink", ".geo", "#coordinates", ".infobox", ".sidebar", ".portalbox",
    ".thumb", "figure", ".gallery", "math", ".mwe-math-element", "sup", ".IPA", ".rt-commentedText",
]

ALWAYS_DROP = [
    "references", "notes", "external links", "see also", "further reading", "sources", "bibliography",
    "citations", "footnotes", "other websites", "related pages",
]

LINK_RE = re.compile(r"\[\[([^\]|]+)\|([^\]]+)\]\]")


@dataclass
class Section:
    heading: str
    paragraphs: list[str] = field(default_factory=list)


@dataclass
class ImageCandidate:
    file: str
    caption: str


@dataclass
class CleanArticle:
    title: str
    sections: list[Section]
    images: list[ImageCandidate]
    links: set[str]
    dropped_sections: list[str]

    def paragraphs(self) -> list[str]:
        return [p for s in self.sections for p in s.paragraphs]

    def text(self) -> str:
        out = []
        for s in self.sections:
            if s.heading:
                out.append(f"## {s.heading}")
            out.extend(s.paragraphs)
        return "\n\n".join(out)


def _title_from_href(href: str) -> str | None:
    href = href.split("#")[0]
    m = re.match(r"^(?:\.?/wiki/|\./)(.+)$", href)
    if not m:
        return None
    title = unquote(m.group(1)).replace("_", " ")
    if ":" in title.split("/")[0] and title.split(":")[0] in {
        "File", "Image", "Category", "Help", "Wikipedia", "Template", "Portal", "Special", "Talk", "Module", "Draft",
    }:
        return None
    return title


def _text(node: Node, links: set[str]) -> str:
    parts: list[str] = []
    for child in node.iter(include_text=True):
        if child.tag == "-text":
            parts.append(child.text(deep=True) or "")
        elif child.tag == "a":
            label = child.text(deep=True, separator="")
            href = child.attributes.get("href") or ""
            cls = child.attributes.get("class") or ""
            target = None if "new" in cls.split() else _title_from_href(href)
            if target and label.strip():
                links.add(target)
                parts.append(f"[[{target}|{label}]]")
            else:
                parts.append(label)
        elif child.tag == "br":
            parts.append(" ")
        else:
            parts.append(_text(child, links))
    return "".join(parts)


def tidy(text: str) -> str:
    text = re.sub(r"\[\s*(?:\d+|[a-z]|citation needed|note \d+)\s*\]", "", text)
    text = re.sub(r"\(\s*\)", "", text)
    text = re.sub(r"\s+", " ", text)
    text = re.sub(r"\s+([.,;:!?])", r"\1", text)
    return text.strip()


def _collect_images(tree: HTMLParser) -> list[ImageCandidate]:
    found: list[ImageCandidate] = []
    seen: set[str] = set()
    for a in tree.css("a"):
        href = a.attributes.get("href") or ""
        m = re.search(r"/wiki/(?:File|Image):(.+)$", href)
        if not m or a.css_first("img") is None:
            continue
        name = unquote(m.group(1)).replace("_", " ")
        if name.lower().endswith((".svg", ".ogg", ".oga", ".webm", ".mid", ".pdf", ".tif", ".tiff")):
            continue
        if name in seen:
            continue
        seen.add(name)
        caption = ""
        parent = a.parent
        for _ in range(4):
            if parent is None:
                break
            cap = parent.css_first("figcaption") or parent.css_first(".thumbcaption")
            if cap is not None:
                caption = tidy(cap.text(deep=True, separator=" "))
                break
            parent = parent.parent
        found.append(ImageCandidate(file=name, caption=caption))
    return found


def clean_html(title: str, html: str, drop_patterns: list[str]) -> CleanArticle:
    tree = HTMLParser(html)
    images = _collect_images(tree)
    for sel in REMOVE_SELECTORS:
        for node in tree.css(sel):
            node.decompose()

    root = tree.css_first(".mw-parser-output") or tree.body
    patterns = [re.compile(p, re.I) for p in drop_patterns]
    sections: list[Section] = [Section(heading="")]
    dropped: list[str] = []
    skipping = False
    links: set[str] = set()

    def heading_text(node: Node) -> str | None:
        if node.tag in ("h2", "h3", "h4"):
            return tidy(node.text(deep=True, separator=" "))
        if node.tag == "div" and "mw-heading" in (node.attributes.get("class") or ""):
            h = node.css_first("h2, h3, h4")
            return tidy(h.text(deep=True, separator=" ")) if h else None
        return None

    if root is None:
        return CleanArticle(title, [], images, set(), [])

    for node in root.iter():
        heading = heading_text(node)
        if heading is not None:
            name = heading.lower()
            skipping = name in ALWAYS_DROP or any(p.search(name) for p in patterns)
            if skipping:
                dropped.append(heading)
            else:
                sections.append(Section(heading=heading))
            continue
        if skipping:
            continue
        if node.tag == "p":
            local: set[str] = set()
            text = tidy(_text(node, local))
            if len(text) >= 40:
                sections[-1].paragraphs.append(text)
                links |= local
        elif node.tag in ("ul", "ol"):
            items = []
            local = set()
            for li in node.css("li"):
                t = tidy(_text(li, local))
                if t and len(t) < 300:
                    items.append(t)
            if 2 <= len(items) <= 12:
                sections[-1].paragraphs.append("; ".join(items) + ".")
                links |= local

    sections = [s for s in sections if s.paragraphs]
    return CleanArticle(title=title, sections=sections, images=images, links=links, dropped_sections=dropped)


def strip_links(text: str) -> str:
    return LINK_RE.sub(r"\2", text)

"""Local review tool: streamlit run pipeline/review/app.py

Shows each escalated article side by side with its source, lets you edit the kid version,
and records Approve / Reject in the article file. Commit the changed files afterwards.
"""

from __future__ import annotations

import getpass
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from iris_pipeline import store  # noqa: E402
from iris_pipeline.review_actions import accept_fixes, approve, describe_reasons, waiting_in_pack  # noqa: E402
from iris_pipeline.config import IMAGES_DIR, all_packs  # noqa: E402

st.set_page_config(page_title="KidzNook review", layout="wide")
IMG_BASE = os.environ.get("IRIS_IMG_BASE", "").rstrip("/")
LINK = re.compile(r"\[\[([^\]|]+)(?:\|([^\]]+))?\]\]")


def readable(text: str) -> str:
    """Show [[Title|words]] links the way a reader sees them: just the words, in blue."""
    return LINK.sub(lambda m: f":blue[{(m.group(2) or m.group(1)).strip()}]", text)


def image_src(name: str) -> str | None:
    local = IMAGES_DIR / name
    if local.exists():
        return str(local)
    return f"{IMG_BASE}/{name}" if IMG_BASE else None


packs = all_packs()
if not packs:
    st.warning("No pack files found in pipeline/packs/.")
    st.stop()

with st.sidebar:
    st.title("KidzNook review")
    all_articles = store.all_articles()
    pending_count = {
        p.pack: sum(1 for a in all_articles if p.pack in a.get("packs", []) and a["review"]["decision"] == "pending")
        for p in packs
    }
    show_done = st.checkbox("Show packs with nothing waiting", value=False)
    pack_choices = packs if show_done else [p for p in packs if pending_count[p.pack]]
    if not pack_choices:
        if st.session_state.get("flash"):
            st.success(st.session_state.pop("flash"))
        st.success("Every topic pack is reviewed. Tick the box above to look at finished packs.")
        st.stop()
    pack = st.selectbox("Topic pack", pack_choices,
                        format_func=lambda p: f"{p.title} ({p.status}, {pending_count[p.pack]} waiting)")
    show_all = st.checkbox("Show all articles, not just ones waiting", value=False)
    articles = [a for a in all_articles if pack.pack in a.get("packs", [])]
    waiting = [a for a in articles if a["review"]["decision"] == "pending"]
    st.write(f"{len(waiting)} waiting · {len(articles)} processed · {len(pack.articles)} in pack")
    if waiting:
        with st.expander(f"Approve all {len(waiting)} waiting"):
            bulk_fixes = st.checkbox("Apply suggested fixes first", value=True, key="bulk-fixes")
            skip_people = st.checkbox("Leave articles with photos of people for me", value=False, key="bulk-people")
            if st.button(f"Approve {len(waiting)} articles", type="primary", key="bulk-go"):
                done = 0
                for w in waiting_in_pack(pack.pack):
                    if skip_people and any("photo" in r for r in w["review"].get("reasons", [])):
                        continue
                    approve(w, by=getpass.getuser(), notes="approved in bulk", with_fixes=bulk_fixes)
                    done += 1
                st.session_state["flash"] = f"Approved {done} articles. Remember to commit the changes."
                st.rerun()
    if st.session_state.get("flash"):
        st.success(st.session_state.pop("flash"))
    listing = articles if show_all else waiting
    if not listing:
        st.success("Nothing waiting for review in this pack.")
        st.stop()
    choice = st.radio("Article", listing, format_func=lambda a: f"{a['title']} [{a['review']['decision']}]")

a = store.load(choice["slug"])
# Every edit box is keyed to this article, so switching articles never carries text across.
K = f"{a['slug']}:"
st.header(a["title"])
st.caption(f"Source: {a['source']['url']} (revision {a['source']['revision']}) · decision: {a['review']['decision']}")

if a["review"].get("reasons"):
    st.warning("Why you're seeing this:\n\n" + "\n".join(f"- {r}" for r in describe_reasons(a)))

checks = a.get("checks", {})
with st.expander("Checks: cuts, fact check, readability", expanded=bool(checks.get("factcheck_issues"))):
    if checks.get("factcheck_issues"):
        st.error("Fact check issues")
        for i in checks["factcheck_issues"]:
            st.write(f"- **{i.get('claim')}** — {i.get('problem')}")
            if "fix" in i:
                st.write(f"  Suggested fix: {i['fix'] or '(remove this sentence)'}")
        if any("fix" in i for i in checks["factcheck_issues"]) and st.button("Accept suggested fixes", key=f"{K}fix"):
            n = accept_fixes(a)
            store.save(a)
            for k in [k for k in st.session_state if str(k).startswith(K)]:
                del st.session_state[k]
            st.session_state["flash"] = f"Applied {n} fix{'es' if n != 1 else ''}. Check the text, then approve."
            st.rerun()
    if checks.get("fixes_applied"):
        st.info("Fixed automatically:\n\n" + "\n".join(
            f"- ~~{f.get('claim')}~~ → {f.get('fix') or '(removed)'}" for f in checks["fixes_applied"]))
    st.write("Readability:", checks.get("readability"))
    st.write("Highest scores:", checks.get("max_scores"), "Limits:", checks.get("limits"))
    if checks.get("cut"):
        st.write("Paragraphs cut automatically:")
        for c in checks["cut"]:
            st.write(f"- _{c['why']}_: {c['paragraph'][:300]}")
    if checks.get("dropped_sections"):
        st.write("Sections dropped:", ", ".join(checks["dropped_sections"]))
    if checks.get("images_dropped"):
        st.write("Images dropped:", checks["images_dropped"])

left, right = st.columns(2)
with left:
    st.subheader("Source (after cleanup)")
    for s in a.get("original", {}).get("sections", []):
        if s["heading"]:
            st.markdown(f"**{s['heading']}**")
        for p in s["paragraphs"]:
            st.markdown(readable(p))

with right:
    with st.expander("Kid version, as it reads on the site", expanded=True):
        if a.get("summary"):
            st.markdown(f"_{readable(a['summary'])}_")
        for s in a.get("sections", []):
            if s["heading"]:
                st.markdown(f"**{s['heading']}**")
            for p in s["paragraphs"]:
                st.markdown(readable(p))
        st.caption("Blue words are links. On the site they only become links once that article is published; otherwise they show as plain words.")
    st.subheader("Kid version (editable)")
    summary = st.text_area("Summary", a.get("summary", ""), height=80, key=f"{K}summary")
    new_sections = []
    for n, s in enumerate(a.get("sections", [])):
        heading = st.text_input(f"Section {n + 1} heading", s["heading"], key=f"{K}h{n}")
        body = st.text_area(f"Section {n + 1} paragraphs (blank line between paragraphs)",
                            "\n\n".join(s["paragraphs"]), height=180, key=f"{K}b{n}")
        paras = [p.strip() for p in body.split("\n\n") if p.strip()]
        if paras:
            new_sections.append({"heading": heading.strip(), "paragraphs": paras})
    gloss_text = st.text_area("Glossary (one per line: word: definition)",
                              "\n".join(f"{g['word']}: {g['definition']}" for g in a.get("glossary", [])), height=100, key=f"{K}gloss")
    st.caption("In the boxes, links look like [[Target title|words]]: kids only see the words. Keep the brackets to keep the link, "
               "or replace the whole thing with plain words to remove it.")

    new_images = []
    if a.get("images"):
        st.subheader("Images")
        for n, img in enumerate(a["images"]):
            src = image_src(img["files"]["640"])
            if src:
                st.image(src, width=320)
            st.caption(f"{img.get('caption', '')} — {img['credit']}" + (" — PHOTO OF A PERSON" if img.get("has_person") else ""))
            keep = st.checkbox("Keep this image", value=img.get("keep", True), key=f"{K}img{n}")
            new_images.append({**img, "keep": keep})

notes = st.text_input("Notes (optional)", a["review"].get("notes", ""), key=f"{K}notes")


def save(decision: str) -> None:
    a["summary"] = summary.strip()
    a["sections"] = new_sections
    a["glossary"] = [
        {"word": w.strip(), "definition": d.strip()}
        for line in gloss_text.splitlines() if ":" in line
        for w, d in [line.split(":", 1)]
    ]
    a["images"] = new_images or a.get("images", [])
    a.pop("previous_approved", None) if decision in ("approved", "rejected") else None
    a["review"].update({
        "decision": decision,
        "by": getpass.getuser(),
        "at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "notes": notes,
    })
    store.save(a)
    st.success(f"Saved: {decision}. Remember to commit the change.")


c1, c2, c3 = st.columns(3)
if c1.button("Approve", type="primary"):
    save("approved")
if c2.button("Reject (leave this article out)"):
    save("rejected")
if c3.button("Save edits, decide later"):
    save("pending")

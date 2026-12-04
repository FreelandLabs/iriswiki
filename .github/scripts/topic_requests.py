"""Builds the body of this week's "Topic requests" issue from the report worker.

Usage: python topic_requests.py <out.md> <archive.json>
Env: SITE_URL, REPORTS_TOKEN. Topics that already have a pack file are cleared from the list.
The topics put in the issue are written to <archive.json>; the workflow clears them from the
worker only after the issue has been created, so each topic is posted once and nothing is lost
if creating the issue fails. A topic asked for again later shows up in a later week's issue.
Topics only ever contain a-z, 0-9, spaces and , & ' - (the worker refuses anything else),
so they can't carry links, @mentions or markdown into the issue.
"""
import json
import os
import re
import sys
import unicodedata
import urllib.request
from pathlib import Path

SITE = os.environ.get("SITE_URL", "https://kidznook.org").rstrip("/")
TOKEN = os.environ["REPORTS_TOKEN"]
PACKS = Path("pipeline/packs")
HEADERS = {"authorization": f"Bearer {TOKEN}", "user-agent": "KidzNook-topic-requests", "content-type": "application/json"}


def slugify(text: str) -> str:  # same as iris_pipeline.config.slugify
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-zA-Z0-9]+", "-", text).strip("-").lower() or "article"


def call(path: str, body: object | None = None) -> bytes:
    req = urllib.request.Request(SITE + path, headers=HEADERS, method="POST" if body is not None else "GET",
                                 data=json.dumps(body).encode() if body is not None else None)
    with urllib.request.urlopen(req, timeout=30) as res:
        return res.read()


requests = json.loads(call("/api/requests") or b"[]")
covered = [r["topic"] for r in requests if (PACKS / f"{slugify(r['topic'])}.yaml").exists()]
if covered:
    call("/api/requests/clear", {"topics": covered})
waiting = [r for r in requests if r["topic"] not in covered]

lines = [
    "Topics grown-ups asked for on the **Ask Jasper** page since the last list, most asked first.",
    "They've been archived off the site's request list, so they won't appear in next week's issue",
    "unless someone asks again.",
    "",
    "To add one: run **Actions → Process a topic pack** and paste the topic.",
    "Close this issue once you've dealt with the topics you want.",
    "",
    "| Asked | Topic |",
    "|---:|---|",
]
lines += [f"| {r['count']} | `{r['topic']}` |" for r in waiting]
if covered:
    lines += ["", "Already have a pack (cleared, not listed): " + ", ".join(f"`{t}`" for t in covered)]
Path(sys.argv[1]).write_text("\n".join(lines) + "\n", encoding="utf-8")
Path(sys.argv[2]).write_text(json.dumps([r["topic"] for r in waiting]), encoding="utf-8")
print(f"{len(waiting)} new, {len(covered)} cleared")

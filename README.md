# KidzNook

A free, ad-free, sign-up-free encyclopedia for kids, adapted from Wikipedia, with Jasper the jerboa as a guide. Children never leave the site: every article is screened, rewritten for an 8-year-old and approved before it goes live.

| Folder | What it is |
| --- | --- |
| `pipeline/` | Python pipeline: fetch, screen, rewrite, fact-check, decide. Topic packs in `pipeline/packs/`, age rules in `pipeline/tiers/age8.yaml`, review app in `pipeline/review/`. |
| `content/articles/` | One JSON file per article (text, checks, review decision). Git history is the audit log. |
| `site/` | Astro website: home, topic packs, articles, search, read-aloud, offline, grown-up gate. |
| `worker/` | Cloudflare Worker for the "Something's wrong?" button. Stores counts only. |
| `.github/workflows/` | Process a pack, monthly refresh, test and publish, deploy worker, pipeline tests. |
| `cloudflare/` | One-time Cloudflare settings (DNS, headers, cache, R2). |

Start with **[NEXT-STEPS.md](NEXT-STEPS.md)**.

## How content flows

1. You start **Actions → Process a topic pack** with a pack name.
2. The pipeline processes it and opens a pull request listing what needs your review.
3. In the pull request's **Review checklist** comment, untick any article to leave out (`/check all` and `/uncheck all` flip every box). Edit wording on the branch if needed.
4. Merge the pull request. Packs with nothing left waiting go live by themselves; the site rebuilds, runs its safety tests and deploys.

## Run things locally

```bash
# Pipeline
cd pipeline && uv venv && uv pip install -e ".[dev,review]" && source .venv/bin/activate
pytest                                         # offline tests
IRIS_LLM=fake IRIS_CONTACT=you@example.org iris run-pack packs/pokemon.yaml --limit 3   # offline trial
streamlit run review/app.py                    # review tool

# Site
cd site && npm install
npm run dev                                    # http://localhost:4321 (published packs only)
npm run preview:review                         # also shows packs/articles still in review
npm test                                       # build fixture site, audit links, browser tests
```

## Safety checks that run on every publish

- Only articles marked `approved` or `auto-approved` in a `published` pack are built.
- A link audit fails the build if any page links outside the site (the only exception is the license link on the parent-gated Credits page) or contains an inline script.
- Browser tests on iPad and Android phone sizes check that pending articles never appear, that links stay inside the site, the parent gate, the report button and accessibility (axe).
- A strict Content Security Policy blocks loading anything from other sites, both as a meta tag and (once Cloudflare is set up) as a header.

## Licenses

Code: MIT. Article text: CC BY-SA 4.0, adapted from Wikipedia. See `CONTENT-LICENSE.md`.

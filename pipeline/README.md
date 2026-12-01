# Iris Wiki content pipeline

Turns a topic pack (`packs/*.yaml`) into kid-safe article files in `../content/articles/`.

```bash
cd pipeline
uv venv && uv pip install -e ".[dev,review]"
source .venv/bin/activate

iris check-pack packs/pokemon.yaml      # are all titles real Wikipedia articles?
iris run-pack packs/pokemon.yaml        # fetch, filter, rewrite, fact-check, decide
iris status                             # what needs review
streamlit run review/app.py             # review escalated articles
iris publish-pack packs/pokemon.yaml    # mark the pack published (after review)
iris refresh                            # monthly: re-check published packs for edits
iris suggest "Ocean animals"            # LLM suggests titles for a new pack
```

Set `IRIS_LLM=fake` to run everything offline with keyword-only screening (useful for testing, never for publishing).

## What each stage does

| Stage | Module | Notes |
| --- | --- | --- |
| Fetch | `wiki.py` | Simple English Wikipedia first (if it has 3+ paragraphs), else English. Identifying User-Agent, retries with backoff. |
| Topic gate | `gate.py` | Category rules from `tiers/age8.yaml`; pack `exclude_titles`. |
| Clean | `clean.py` | Strips references, tables, navboxes, external links; drops sections by heading; keeps internal links as `[[Title|text]]`. |
| Screen | `screen.py` | Keyword cut, then LLM scores every paragraph; anything over the tier limit is cut automatically. |
| Rewrite | `rewrite.py` | LLM rewrites to the tier's reading level from the screened text only, then re-screens. |
| Fact check | `factcheck.py` | Separate LLM pass: lists claims in the rewrite not supported by the source. |
| Images | `images.py` | Commons license check, resize to WebP, LLM image check. Unsafe images are dropped; photos of people are escalated. |
| Decide | `decide.py` | Auto-approve or escalate with reasons; calibration mode and the 10% sample. |

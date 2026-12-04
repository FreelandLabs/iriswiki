# Next steps

Work through these in order. Times are rough estimates.

## 1. Put the project on GitHub (15 min)

```bash
cd kidznook   # optional: rename the iris-wiki folder to kidznook first
git init -b main
git add .
git commit -m "KidzNook: initial project"
gh repo create kidznook --public --source . --push   # or create the repo on github.com and push
```

A public repository keeps GitHub Pages free. The content is openly licensed anyway; keys go in secrets, never in files.

In the repo on github.com:

- **Settings → Pages → Build and deployment → Source:** GitHub Actions.
- **Settings → Actions → General → Workflow permissions:** Read and write, and tick **Allow GitHub Actions to create and approve pull requests**.

## 2. Add secrets and variables (10 min)

**Settings → Secrets and variables → Actions.**

Secrets:

| Name | Value |
| --- | --- |
| `ANTHROPIC_API_KEY` | Your LLM API key. Set a monthly spend limit in the provider's console. |
| `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY` | From step 4 (can wait) |
| `CLOUDFLARE_API_TOKEN` | From step 4 (can wait) |

Variables:

| Name | Value |
| --- | --- |
| `IRIS_CONTACT` | An email or URL Wikimedia can reach you at (required by their API policy) |
| `IRIS_LLM_MODEL` | Optional. Defaults to `claude-haiku-5-5` |
| `SITE_URL` | `https://yourdomain.org` (or your github.io address for now) |
| `CONTACT_EMAIL` | Shown to grown-ups on the site |
| `DONATE_URL`, `DONATE_LABEL` | Optional. Your support page (e.g. `https://ko-fi.com/yourname`, `Ko-fi`). Shown only behind the grown-up gate; leave empty to hide it. |
| `IMG_BASE` | `https://img.yourdomain.org` (from step 4) |
| `R2_BUCKET`, `CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_ZONE_ID` | From step 4 |

## 3. First trial run (30 min)

1. **Actions → Process a topic pack → Run workflow**: pack `beethoven-and-piano`, limit `5`.
2. It opens a pull request. Read its description: every article is escalated for now ("calibration"), which is expected for the first 3 packs.
3. Check out the branch locally and review:
   ```bash
   git fetch && git checkout pack/beethoven-and-piano
   cd pipeline && uv venv && uv pip install -e ".[dev,review]" && source .venv/bin/activate
   streamlit run review/app.py
   ```
4. If the titles check reported missing titles, fix them in the pack file.
5. If the trial looks right, run the full pack (leave limit empty) and review everything, then save:
   ```bash
   git add content && git commit -m "Review Beethoven pack" && git push
   ```
6. Merge the pull request. **Go live after merge** applies the **Review checklist** comment (ticked = approved with the fact checker's fixes, unticked = left out), publishes every pack with nothing left waiting, and redeploys the site. Comment `/check all` or `/uncheck all` on the pull request to flip every box at once.

Images are skipped until R2 is set up (the run warns and carries on). Articles still work without pictures.

## 4. Domain, Cloudflare and R2 (1–2 hours)

Follow **[cloudflare/README.md](cloudflare/README.md)**: DNS and certificate (order matters), security header rule, cache rule, R2 bucket on `img.yourdomain`, report worker, API token. Then fill in the remaining secrets and variables from step 2 and re-run the pack so images get uploaded.

## 5. Keep going, one pack at a time

Suggested order: `beethoven-and-piano` → `trans-siberian-orchestra` → `lord-of-the-rings` → `pokemon` → `dnd-monsters`. After 3 published packs, calibration ends and only flagged articles plus a 10% sample come to you.

New pack ideas: `iris suggest "Ocean animals"` prints candidate titles to paste into a new file in `pipeline/packs/`.

## 6. Before telling other families about it

- [ ] Try it with your daughter and a few friends on real iPads and Android tablets.
- [ ] Optional: turn on `RUN_LLM_TESTS=1` (repository variable) so the known-bad paragraph set runs against the real model, and add any miss you find to `pipeline/tests/known_bad.yaml`.
- [ ] Short check of the attribution and privacy approach with someone who knows open licensing.

## Topic requests

Grown-ups can suggest topics on the **Ask Jasper** page (`/ask/`, behind the math gate; it's also offered when a search finds nothing). Only the topic words and a count are stored.

To see them:
1. Make a long random token: `openssl rand -hex 32`.
2. In `worker/`, run `npx wrangler secret put REPORTS_TOKEN` and paste it.
3. Add the same value as a GitHub secret named `REPORTS_TOKEN` in the `default` environment.

Every Monday the **Topic requests** workflow opens a new issue labelled `topic-requests` with the topics asked for since the week before, then archives them off the site's list so they aren't posted again (a topic asked for again later shows up in a later week's issue). To add one, paste it into **Process a topic pack**; close the issue when you're done with it.

## Popular articles (optional)

Article pages have a "More to read" sidebar (beside the page on wide screens, below it on phones) with **New in the library** and **Popular right now**. "Popular" needs a free Cloudflare D1 database for the view counts:

1. In `worker/`, run `npx wrangler d1 create kidznook-views`.
2. In `worker/wrangler.toml`, remove the `#` from the four `[[d1_databases]]` lines and paste the `database_id` it printed.
3. Commit and push. The worker redeploys and creates its table on first use.

Until then, the sidebar shows only "New in the library". Each article view adds 1 to that article's count for the day (once per visit); nothing about the reader is stored, and counts older than 90 days are deleted.

## Monthly

The **Monthly refresh** workflow runs on the 3rd. Review its pull request and merge. Glance at reported pages: `curl -H "authorization: Bearer $TOKEN" https://yourdomain.org/api/reports` (after setting `REPORTS_TOKEN`, see `cloudflare/README.md`).

## Known limits of this first version

- The LLM prompts are a starting point; expect to tune `pipeline/prompts/*.md` and `pipeline/tiers/age8.yaml` during the first packs.
- Unsafe images are dropped automatically; photos of real people always come to you.
- The parent gate is a speed bump for young children, not real security (nothing behind it is harmful).
- Wikipedia's images for Pokémon, The Lord of the Rings and D&D are mostly not freely licensed, so those articles will have few or no pictures.

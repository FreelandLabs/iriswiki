# Content

- `articles/<slug>.json`: one file per article, written by the pipeline and edited by the review app. Git history is the audit log of every change and decision.
- `reports/<pack>.md`: summary of the last pipeline run for a pack (used as the pull request description).
- `images/`: processed images, uploaded to Cloudflare R2. Not committed to git.

An article is published when its `review.decision` is `approved` or `auto-approved` **and** at least one of its packs has `status: published`.

If a published article changes on Wikipedia, the refresh keeps the last approved version in `previous_approved`, and the site keeps showing it until the new version is approved.

Text is CC BY-SA 4.0 (see `../CONTENT-LICENSE.md`).

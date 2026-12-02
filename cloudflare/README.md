# Cloudflare settings (set once, by hand)

GitHub Pages hosts the site; Cloudflare's free plan sits in front for HTTPS, caching and security headers. R2 stores images.

## 1. DNS and certificate (order matters)

1. Add your domain to Cloudflare and switch its nameservers at your registrar.
2. Add the GitHub Pages records as **DNS only (grey cloud)**:
   - `A` records for the apex (`@`) → `185.199.108.153`, `185.199.109.153`, `185.199.110.153`, `185.199.111.153`
   - `CNAME www` → `<your-github-username>.github.io`
   (Check GitHub's "Managing a custom domain" page for the current addresses.)
3. In GitHub → repo **Settings → Pages**, set the custom domain. Wait until the certificate is issued (about 15 minutes), then tick **Enforce HTTPS**.
4. Back in Cloudflare, switch those records to **Proxied (orange cloud)**.
5. **SSL/TLS → Overview:** set mode to **Full** (not Flexible, not Full strict). Full keeps working when GitHub renews its certificate.

## 2. Security headers (Rules → Transform Rules → Modify Response Header)

Create one rule, "KidzNook security headers", matching **All incoming requests**, with **Set static** headers:

| Header | Value |
| --- | --- |
| `Content-Security-Policy` | `default-src 'self'; img-src 'self' data: https://img.kidznook.org; script-src 'self' 'wasm-unsafe-eval'; style-src 'self' 'unsafe-inline'; font-src 'self'; connect-src 'self'; worker-src 'self'; manifest-src 'self'; base-uri 'self'; form-action 'self'; object-src 'none'; frame-ancestors 'none'` |
| `Referrer-Policy` | `no-referrer` |
| `Permissions-Policy` | `camera=(), microphone=(), geolocation=(), payment=(), usb=(), interest-cohort=()` |
| `X-Content-Type-Options` | `nosniff` |
| `Strict-Transport-Security` | `max-age=31536000` |

The site also sends the same CSP as a `<meta>` tag, so it is protected even before this rule exists.

## 3. Cache rule (Rules → Cache Rules)

Rule "Cache KidzNook pages": hostname equals `kidznook.org` **and** URI path does not start with `/api/` → **Eligible for cache**, Edge TTL **4 hours**, Browser TTL **respect origin**. The publish workflow purges the cache after each deploy.

## 4. R2 images

1. **R2 → Create bucket** (e.g. `kidznook-images`).
2. Bucket **Settings → Custom Domains → Connect Domain** → `img.kidznook.org`.
3. **R2 → Manage API tokens → Create API token** with *Object Read & Write* on that bucket. Save the Access Key ID and Secret as GitHub secrets `R2_ACCESS_KEY_ID` and `R2_SECRET_ACCESS_KEY`.

## 5. Report worker

```bash
cd worker
npm install
npx wrangler login
npx wrangler kv namespace create REPORTS   # paste the id into wrangler.toml
# edit wrangler.toml: replace kidznook.org in the route
npx wrangler deploy
```

After that, pushes to `worker/` deploy automatically.

Un-hide a page after checking it: `npx wrangler kv key put --binding REPORTS hidden '[]' --remote` (or remove just that slug from the list).

## 6. API token for GitHub Actions

**My Profile → API Tokens → Create Token → Custom token** with these permissions:

| Type | Permission | Access |
|---|---|---|
| Account | Workers Scripts | Edit |
| Account | Workers KV Storage | Edit |
| Account | D1 | Edit (only needed for "Popular" articles) |
| Zone | Workers Routes | Edit |
| Zone | Cache Purge | Purge |

Set **Account Resources** to *Include → your account* and **Zone Resources** to *Include → Specific zone → kidznook.org*. Save it as the GitHub secret `CLOUDFLARE_API_TOKEN` (environment `default`). If you edit an existing token instead of making a new one, the secret doesn't change.

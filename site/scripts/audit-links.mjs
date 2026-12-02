// Fails the build if any page could send a child off the site, or carries an inline script.
// Usage: node scripts/audit-links.mjs dist
import fs from 'node:fs';
import path from 'node:path';

const dir = process.argv[2] || 'dist';
const imgBase = process.env.PUBLIC_IMG_BASE || '';
const imgOrigin = imgBase.startsWith('http') ? new URL(imgBase).origin : null;
const LICENSE = 'https://creativecommons.org/licenses/by-sa/4.0/';
const DONATE = process.env.PUBLIC_DONATE_URL || '';
const COMPANY = process.env.PUBLIC_COMPANY_URL || '';

const files = [];
(function walk(d) {
  for (const e of fs.readdirSync(d, { withFileTypes: true })) {
    const p = path.join(d, e.name);
    if (e.isDirectory()) walk(p);
    else if (e.name.endsWith('.html')) files.push(p);
  }
})(dir);

const problems = [];
const attr = /\s(href|src|srcset|action|formaction|poster|data)\s*=\s*"([^"]*)"/gi;
for (const file of files) {
  const html = fs.readFileSync(file, 'utf8');
  for (const m of html.matchAll(attr)) {
    const [, name, value] = m;
    const urls = name.toLowerCase() === 'srcset' ? value.split(',').map((s) => s.trim().split(/\s+/)[0]) : [value];
    for (const u of urls) {
      if (!u || u.startsWith('/') || u.startsWith('#') || u.startsWith('data:image/')) continue;
      if (/^(javascript|vbscript):/i.test(u)) { problems.push(`${file}: script URL in ${name}`); continue; }
      if (/^(https?:)?\/\//i.test(u)) {
        const abs = u.startsWith('//') ? 'https:' + u : u;
        const origin = new URL(abs).origin;
        if (abs === LICENSE && name.toLowerCase() === 'href') {
          if (!/credits/.test(file)) problems.push(`${file}: license link outside the Credits page`);
          continue;
        }
        if (DONATE && abs === DONATE && name.toLowerCase() === 'href') {
          if (!/grown-ups/.test(file)) problems.push(`${file}: donation link outside the grown-ups page`);
          continue;
        }
        if (COMPANY && abs === COMPANY && name.toLowerCase() === 'href') {
          if (!/grown-ups/.test(file)) problems.push(`${file}: company link outside the grown-ups page`);
          continue;
        }
        if (imgOrigin && origin === imgOrigin && ['src', 'srcset'].includes(name.toLowerCase())) continue;
        problems.push(`${file}: outside address in ${name}: ${u}`);
        continue;
      }
      if (/^[a-z][a-z0-9+.-]*:/i.test(u)) problems.push(`${file}: unexpected scheme in ${name}: ${u}`);
    }
  }
  for (const m of html.matchAll(/<script\b([^>]*)>([\s\S]*?)<\/script>/gi)) {
    if (!/\ssrc=/.test(m[1]) && m[2].trim()) problems.push(`${file}: inline <script> (blocked by the CSP)`);
  }
  if (/wikipedia\.org|wikimedia\.org/i.test(html.replace(/<code>[^<]*<\/code>/g, '')) && !/credits/.test(file)) {
    problems.push(`${file}: mentions a Wikipedia address outside the Credits page`);
  }
}

if (problems.length) {
  console.error(`Link audit FAILED (${problems.length} problem(s)):\n` + problems.map((p) => '  - ' + p).join('\n'));
  process.exit(1);
}
console.log(`Link audit passed: ${files.length} pages, no outside links.`);

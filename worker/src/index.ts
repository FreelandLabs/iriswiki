// KidzNook report endpoint. Stores only counts per article and reason: no IPs, no text, no identifiers.
//   POST /api/report  {"slug": "rabbit", "rev": "123", "reason": "scary"}  -> 204
//   GET  /api/hidden  -> ["slug", ...]  (articles with 2+ "not_for_kids" reports, hidden until a grown-up checks)
//   GET  /api/reports -> counts, only with header "authorization: Bearer <REPORTS_TOKEN>"
//   POST /api/view     {"slug": "rabbit"} -> 204   (adds 1 to that article's count for today; nothing about the reader is stored)
//   GET  /api/popular  -> ["slug", ...]  most-read articles over the last 30 days (cached 10 minutes)
//   POST /api/request  {"topic": "jerboas"} -> 204   (sent by a grown-up from /ask/; stores the topic words and a count only)
//   GET  /api/requests -> [{topic, count}], most asked first (token required)
//   POST /api/requests/clear {"topics": ["jerboas"]} -> 204   (token required; removes handled topics)
//   POST /api/suggest  {"slug","rev","kind","part","text"} -> 204   (a grown-up's edit suggestion; opens an issue
//                      in SUGGEST_REPO with GITHUB_TOKEN. Nothing about the sender is sent or stored.)

export interface Env {
  REPORTS: KVNamespace;
  REPORTS_TOKEN?: string;
  HIDE_AFTER?: string;
  VIEWS?: D1Database; // optional: without it, view counting and "Popular" are simply off
  SUGGEST_REPO?: string; // "owner/repo" that receives edit suggestions as issues (ideally private)
  GITHUB_TOKEN?: string; // fine-grained token: Issues read & write on SUGGEST_REPO only
  SITE_URL?: string;
  SUGGEST_PER_DAY?: string;
}

const SCHEMA = `CREATE TABLE IF NOT EXISTS views (
  slug TEXT NOT NULL, day TEXT NOT NULL, n INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (slug, day))`;
let schemaReady: Promise<unknown> | null = null;
const ensureSchema = (db: D1Database) =>
  (schemaReady ??= db.prepare(SCHEMA).run().catch((e) => {
    schemaReady = null;
    throw e;
  }));
const dayString = (offsetDays = 0) => new Date(Date.now() - offsetDays * 86_400_000).toISOString().slice(0, 10);

const REASONS = new Set(['scary', 'confusing', 'wrong', 'not_for_kids']);
const SLUG = /^[a-z0-9-]{1,120}$/;
// Letters, numbers, spaces and a little punctuation only: no @, links, or markdown can get through.
const TOPIC = /^[a-z0-9][a-z0-9 ,&'-]{1,59}$/;
const MAX_TOPICS = 500;

export function normalizeTopic(raw: unknown): string | null {
  const t = String(raw ?? '')
    .normalize('NFKC')
    .toLowerCase()
    .replace(/[\u2018\u2019]/g, "'")
    .replace(/\s+/g, ' ')
    .trim();
  return TOPIC.test(t) ? t : null;
}

// Edit suggestions from grown-ups.
const KINDS: Record<string, string> = {
  fact: 'A fact is wrong',
  hard: 'Hard to understand',
  missing: 'Something important is missing',
  kids: 'Not right for kids',
  picture: 'A picture',
  other: 'Something else',
};
// No links, e-mail addresses or @mentions, so the issue can't be used for spam or to ping people.
const SUGGEST_BAD = /(https?:|www\.|@|\]\()/i;

export function cleanSuggestion(raw: unknown, min: number, max: number): string | null {
  const t = String(raw ?? '')
    .normalize('NFKC')
    .replace(/[\u0000-\u0009\u000b-\u001f\u007f]/g, '')
    .replace(/[`~]{3,}/g, '') // can't break out of the code block it's shown in
    .replace(/\n{3,}/g, '\n\n')
    .trim();
  if (t.length < min || t.length > max || SUGGEST_BAD.test(t)) return null;
  return t;
}

const authorized = (req: Request, env: Env) =>
  !!env.REPORTS_TOKEN && req.headers.get('authorization') === `Bearer ${env.REPORTS_TOKEN}`;

const json = (data: unknown, status = 200, extra: Record<string, string> = {}) =>
  new Response(JSON.stringify(data), {
    status,
    headers: { 'content-type': 'application/json', 'cache-control': 'no-store', ...extra },
  });

export default {
  async fetch(req: Request, env: Env): Promise<Response> {
    const url = new URL(req.url);

    if (url.pathname === '/api/report' && req.method === 'POST') {
      if (Number(req.headers.get('content-length') || 0) > 500) return json({ error: 'too large' }, 413);
      let body: { slug?: string; rev?: string; reason?: string };
      try {
        body = await req.json();
      } catch {
        return json({ error: 'bad json' }, 400);
      }
      const slug = String(body.slug || '');
      const reason = String(body.reason || '');
      if (!SLUG.test(slug) || !REASONS.has(reason)) return json({ error: 'bad request' }, 400);

      const key = `count:${slug}:${reason}`;
      const count = Number((await env.REPORTS.get(key)) || 0) + 1;
      await env.REPORTS.put(key, String(count));

      const hideAfter = Number(env.HIDE_AFTER || 2);
      if (reason === 'not_for_kids' && count >= hideAfter) {
        const hidden: string[] = JSON.parse((await env.REPORTS.get('hidden')) || '[]');
        if (!hidden.includes(slug)) {
          hidden.push(slug);
          await env.REPORTS.put('hidden', JSON.stringify(hidden));
        }
      }
      return new Response(null, { status: 204 });
    }

    if (url.pathname === '/api/view' && req.method === 'POST') {
      if (Number(req.headers.get('content-length') || 0) > 200) return json({ error: 'too large' }, 413);
      let body: { slug?: string };
      try {
        body = await req.json();
      } catch {
        return json({ error: 'bad json' }, 400);
      }
      const slug = String(body.slug || '');
      if (!SLUG.test(slug)) return json({ error: 'bad request' }, 400);
      if (env.VIEWS) {
        await ensureSchema(env.VIEWS);
        await env.VIEWS.prepare(
          'INSERT INTO views (slug, day, n) VALUES (?1, ?2, 1) ON CONFLICT (slug, day) DO UPDATE SET n = n + 1',
        ).bind(slug, dayString()).run();
        // Now and then, forget counts older than 90 days.
        if (Math.random() < 0.01) await env.VIEWS.prepare('DELETE FROM views WHERE day < ?1').bind(dayString(90)).run();
      }
      return new Response(null, { status: 204 });
    }

    if (url.pathname === '/api/popular' && req.method === 'GET') {
      const cache = (caches as unknown as { default: Cache }).default;
      const cacheKey = new Request(url.origin + '/api/popular');
      const hit = await cache.match(cacheKey);
      if (hit) return hit;
      let slugs: string[] = [];
      if (env.VIEWS) {
        await ensureSchema(env.VIEWS);
        const rows = await env.VIEWS.prepare(
          'SELECT slug, SUM(n) AS total FROM views WHERE day >= ?1 GROUP BY slug ORDER BY total DESC, slug LIMIT 30',
        ).bind(dayString(30)).all<{ slug: string }>();
        slugs = (rows.results || []).map((r) => r.slug);
      }
      const res = json(slugs, 200, { 'cache-control': 'public, max-age=600' });
      await cache.put(cacheKey, res.clone());
      return res;
    }

    if (url.pathname === '/api/hidden' && req.method === 'GET') {
      const hidden = (await env.REPORTS.get('hidden')) || '[]';
      return new Response(hidden, { headers: { 'content-type': 'application/json', 'cache-control': 'max-age=60' } });
    }

    if (url.pathname === '/api/request' && req.method === 'POST') {
      if (Number(req.headers.get('content-length') || 0) > 300) return json({ error: 'too large' }, 413);
      let body: { topic?: string };
      try {
        body = await req.json();
      } catch {
        return json({ error: 'bad json' }, 400);
      }
      const topic = normalizeTopic(body.topic);
      if (!topic) return json({ error: 'bad topic' }, 400);
      const key = `req:${topic}`;
      const existing = await env.REPORTS.get(key);
      if (existing === null) {
        const total = Number((await env.REPORTS.get('req-total')) || 0);
        if (total >= MAX_TOPICS) return json({ error: 'request list is full' }, 429);
        await env.REPORTS.put('req-total', String(total + 1));
      }
      await env.REPORTS.put(key, String(Number(existing || 0) + 1));
      return new Response(null, { status: 204 });
    }

    if (url.pathname === '/api/requests' && req.method === 'GET') {
      if (!authorized(req, env)) return json({ error: 'unauthorized' }, 401);
      const out: { topic: string; count: number }[] = [];
      let cursor: string | undefined;
      do {
        const page = await env.REPORTS.list({ prefix: 'req:', cursor });
        for (const k of page.keys) out.push({ topic: k.name.slice(4), count: Number((await env.REPORTS.get(k.name)) || 0) });
        cursor = page.list_complete ? undefined : page.cursor;
      } while (cursor);
      out.sort((a, b) => b.count - a.count || a.topic.localeCompare(b.topic));
      return json(out);
    }

    if (url.pathname === '/api/requests/clear' && req.method === 'POST') {
      if (!authorized(req, env)) return json({ error: 'unauthorized' }, 401);
      let body: { topics?: unknown[] };
      try {
        body = await req.json();
      } catch {
        return json({ error: 'bad json' }, 400);
      }
      let removed = 0;
      for (const raw of Array.isArray(body.topics) ? body.topics.slice(0, 100) : []) {
        const topic = normalizeTopic(raw);
        if (topic && (await env.REPORTS.get(`req:${topic}`)) !== null) {
          await env.REPORTS.delete(`req:${topic}`);
          removed += 1;
        }
      }
      if (removed) {
        const total = Number((await env.REPORTS.get('req-total')) || 0);
        await env.REPORTS.put('req-total', String(Math.max(0, total - removed)));
      }
      return new Response(null, { status: 204 });
    }

    if (url.pathname === '/api/suggest' && req.method === 'POST') {
      if (!env.SUGGEST_REPO || !env.GITHUB_TOKEN) return json({ error: 'not set up' }, 503);
      if (Number(req.headers.get('content-length') || 0) > 4000) return json({ error: 'too large' }, 413);
      let body: { slug?: string; rev?: string; kind?: string; part?: string; text?: string };
      try {
        body = await req.json();
      } catch {
        return json({ error: 'bad json' }, 400);
      }
      const slug = String(body.slug || '');
      const rev = String(body.rev || '').replace(/[^0-9]/g, '').slice(0, 15);
      const kind = KINDS[String(body.kind || '')];
      const part = cleanSuggestion(body.part || 'The whole page', 1, 100);
      const text = cleanSuggestion(body.text, 10, 1000);
      if (!SLUG.test(slug) || !kind || !part || !text) return json({ error: 'bad request' }, 400);

      // A simple daily cap so a flood of spam can't fill the issue list.
      const dayKey = `sug-day:${dayString()}`;
      const today = Number((await env.REPORTS.get(dayKey)) || 0);
      if (today >= Number(env.SUGGEST_PER_DAY || 25)) return json({ error: 'too many today' }, 429);
      await env.REPORTS.put(dayKey, String(today + 1), { expirationTtl: 3 * 86_400 });

      const site = (env.SITE_URL || url.origin).replace(/\/$/, '');
      const issue = {
        title: `Edit suggestion: ${slug} (${kind.toLowerCase()})`,
        body: [
          `**Article:** ${site}/a/${slug}/`,
          `**What kind:** ${kind}`,
          `**Which part:** ${part.replace(/[\n\r]+/g, ' ')}`,
          rev ? `**Wikipedia revision shown:** ${rev}` : '',
          '',
          '**Suggestion:**',
          '```text',
          text,
          '```',
          '',
          '_Sent from the grown-ups\' suggestion form on KidzNook. Nothing about the sender is kept. To make the change, edit_ ' +
            `\`content/articles/${slug}.json\` _on \`main\`, then close this issue._`,
        ].filter((l, i) => l !== '' || i > 3).join('\n'),
        labels: ['edit-suggestion'],
      };
      const gh = await fetch(`https://api.github.com/repos/${env.SUGGEST_REPO}/issues`, {
        method: 'POST',
        headers: {
          authorization: `Bearer ${env.GITHUB_TOKEN}`,
          accept: 'application/vnd.github+json',
          'x-github-api-version': '2022-11-28',
          'user-agent': 'kidznook-suggestions',
          'content-type': 'application/json',
        },
        body: JSON.stringify(issue),
      });
      if (!gh.ok) {
        console.log('GitHub issue failed', gh.status, (await gh.text()).slice(0, 300));
        return json({ error: 'could not send' }, 502);
      }
      return new Response(null, { status: 204 });
    }

    if (url.pathname === '/api/reports' && req.method === 'GET') {
      if (!authorized(req, env)) {
        return json({ error: 'unauthorized' }, 401);
      }
      const out: Record<string, number> = {};
      let cursor: string | undefined;
      do {
        const page = await env.REPORTS.list({ prefix: 'count:', cursor });
        for (const k of page.keys) out[k.name.slice(6)] = Number((await env.REPORTS.get(k.name)) || 0);
        cursor = page.list_complete ? undefined : page.cursor;
      } while (cursor);
      return json({ counts: out, hidden: JSON.parse((await env.REPORTS.get('hidden')) || '[]') });
    }

    return json({ error: 'not found' }, 404);
  },
};

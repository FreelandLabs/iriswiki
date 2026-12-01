// KidzNook report endpoint. Stores only counts per article and reason: no IPs, no text, no identifiers.
//   POST /api/report  {"slug": "rabbit", "rev": "123", "reason": "scary"}  -> 204
//   GET  /api/hidden  -> ["slug", ...]  (articles with 2+ "not_for_kids" reports, hidden until a grown-up checks)
//   GET  /api/reports -> counts, only with header "authorization: Bearer <REPORTS_TOKEN>"

export interface Env {
  REPORTS: KVNamespace;
  REPORTS_TOKEN?: string;
  HIDE_AFTER?: string;
}

const REASONS = new Set(['scary', 'confusing', 'wrong', 'not_for_kids']);
const SLUG = /^[a-z0-9-]{1,120}$/;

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

    if (url.pathname === '/api/hidden' && req.method === 'GET') {
      const hidden = (await env.REPORTS.get('hidden')) || '[]';
      return new Response(hidden, { headers: { 'content-type': 'application/json', 'cache-control': 'max-age=60' } });
    }

    if (url.pathname === '/api/reports' && req.method === 'GET') {
      if (!env.REPORTS_TOKEN || req.headers.get('authorization') !== `Bearer ${env.REPORTS_TOKEN}`) {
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

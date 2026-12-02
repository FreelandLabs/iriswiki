// slug -> title for every published article. The sidebar uses it to turn the "Popular" list
// (slugs only, from /api/popular) into links, and to skip anything that isn't published.
import { liveArticles } from '../lib/content';

export function GET() {
  const index = Object.fromEntries(liveArticles().map((a) => [a.slug, a.title]));
  return new Response(JSON.stringify(index), { headers: { 'content-type': 'application/json' } });
}

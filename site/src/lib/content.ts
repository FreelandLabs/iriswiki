// Reads approved articles and published packs at build time. Nothing here runs in the browser.
import fs from 'node:fs';
import path from 'node:path';
import YAML from 'yaml';

const CONTENT_DIR = process.env.IRIS_CONTENT_DIR
  ? path.resolve(process.env.IRIS_CONTENT_DIR)
  : path.resolve(process.cwd(), '../content');
const PACKS_DIR = process.env.IRIS_PACKS_DIR
  ? path.resolve(process.env.IRIS_PACKS_DIR)
  : path.resolve(process.cwd(), '../pipeline/packs');
// Local preview only: also show packs and articles still in review. Never set in CI.
export const PREVIEW = process.env.IRIS_PREVIEW === '1';

export const IMG_BASE = (import.meta.env.PUBLIC_IMG_BASE || '/img').replace(/\/$/, '');

export interface Pack {
  pack: string;
  title: string;
  status: 'draft' | 'in-review' | 'published';
  iris_pose?: string;
  cover?: string;
  published_on?: string;
  articles: string[];
}

export interface Image {
  files: Record<string, string>;
  width: number;
  height: number;
  alt: string;
  caption: string;
  credit: string;
  source_file: string;
  source_url: string;
  keep?: boolean;
  has_person?: boolean;
}

export interface Section { heading: string; paragraphs: string[] }
export interface Gloss { word: string; definition: string }

export interface Article {
  slug: string;
  title: string;
  aliases?: string[];
  packs: string[];
  summary: string;
  sections: Section[];
  glossary: Gloss[];
  images: Image[];
  source: { wiki: string; title: string; revision: number; url: string; history_url: string; license: string };
  review: { decision: string; at?: string };
  previous_approved?: Pick<Article, 'summary' | 'sections' | 'glossary' | 'images' | 'source'>;
}

let packsCache: Pack[] | null = null;
let articlesCache: Article[] | null = null;

export function livePacks(): Pack[] {
  if (packsCache) return packsCache;
  if (!fs.existsSync(PACKS_DIR)) return (packsCache = []);
  packsCache = fs
    .readdirSync(PACKS_DIR)
    .filter((f) => f.endsWith('.yaml'))
    .map((f) => YAML.parse(fs.readFileSync(path.join(PACKS_DIR, f), 'utf8')) as Pack)
    .filter((p) => p && (p.status === 'published' || (PREVIEW && p.status === 'in-review')))
    .sort((a, b) => (b.published_on || '').localeCompare(a.published_on || '') || a.title.localeCompare(b.title));
  return packsCache;
}

function liveVersion(a: Article): Article | null {
  const d = a.review?.decision;
  if (d === 'approved' || d === 'auto-approved') return a;
  if (d === 'pending' && a.previous_approved) return { ...a, ...a.previous_approved };
  if (PREVIEW && d === 'pending') return a;
  return null;
}

export function liveArticles(): Article[] {
  if (articlesCache) return articlesCache;
  const dir = path.join(CONTENT_DIR, 'articles');
  const packIds = new Set(livePacks().map((p) => p.pack));
  if (!fs.existsSync(dir)) return (articlesCache = []);
  articlesCache = fs
    .readdirSync(dir)
    .filter((f) => f.endsWith('.json'))
    .map((f) => JSON.parse(fs.readFileSync(path.join(dir, f), 'utf8')) as Article)
    .map(liveVersion)
    .filter((a): a is Article => !!a && a.sections.length > 0)
    .map((a) => ({ ...a, packs: a.packs.filter((p) => packIds.has(p)), images: (a.images || []).filter((i) => i.keep !== false) }))
    .filter((a) => a.packs.length > 0)
    .sort((a, b) => a.title.localeCompare(b.title));
  return articlesCache;
}

let indexCache: Map<string, string> | null = null;
function titleIndex(): Map<string, string> {
  if (indexCache) return indexCache;
  indexCache = new Map();
  for (const a of liveArticles()) {
    for (const name of [a.title, a.source.title, ...(a.aliases || [])]) indexCache.set(name.toLowerCase(), a.slug);
  }
  return indexCache;
}

export function articlesInPack(pack: string): Article[] {
  return liveArticles().filter((a) => a.packs.includes(pack));
}

const esc = (s: string) =>
  s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');

const LINK = /\[\[([^\]|]+)\|([^\]]+)\]\]/g;

/** Turn stored text into safe HTML: links only to published articles, glossary words become buttons. */
export function renderText(text: string, currentSlug: string, glossary: Gloss[], used: Set<string>): string {
  const index = titleIndex();
  let out = '';
  let last = 0;
  const plain = (s: string) => {
    let html = esc(s);
    const buttons: string[] = [];
    for (const g of glossary) {
      const key = g.word.toLowerCase();
      if (used.has(key)) continue;
      const re = new RegExp(`\\b(${esc(g.word).replace(/[.*+?^${}()|[\]\\]/g, '\\$&')})\\b`, 'i');
      const m = html.match(re);
      if (m) {
        used.add(key);
        buttons.push(`<button type="button" class="gloss" data-def="${esc(g.definition)}" aria-expanded="false">${m[1]}</button>`);
        html = html.replace(re, `\u0000${buttons.length - 1}\u0000`);
      }
    }
    return html.replace(/\u0000(\d+)\u0000/g, (_, i) => buttons[Number(i)]);
  };
  for (const m of text.matchAll(LINK)) {
    out += plain(text.slice(last, m.index));
    const slug = index.get(m[1].trim().toLowerCase());
    out += slug && slug !== currentSlug ? `<a href="/a/${slug}/">${esc(m[2])}</a>` : plain(m[2]);
    last = (m.index ?? 0) + m[0].length;
  }
  out += plain(text.slice(last));
  return out;
}

export function plainText(text: string): string {
  return text.replace(LINK, '$2');
}

export function readNext(a: Article, max = 4): Article[] {
  const index = titleIndex();
  const bySlug = new Map(liveArticles().map((x) => [x.slug, x]));
  const picks: Article[] = [];
  const seen = new Set([a.slug]);
  for (const s of a.sections)
    for (const p of s.paragraphs)
      for (const m of p.matchAll(LINK)) {
        const slug = index.get(m[1].trim().toLowerCase());
        if (slug && !seen.has(slug) && bySlug.has(slug)) {
          seen.add(slug);
          picks.push(bySlug.get(slug)!);
        }
      }
  for (const other of articlesInPack(a.packs[0])) {
    if (picks.length >= max) break;
    if (!seen.has(other.slug)) {
      seen.add(other.slug);
      picks.push(other);
    }
  }
  return picks.slice(0, max);
}

/** When an article went live: the later of its approval and its pack's publish date. */
function addedOn(a: Article): string {
  const packDates = livePacks().filter((p) => a.packs.includes(p.pack)).map((p) => p.published_on || '');
  return [(a.review.at || '').slice(0, 10), ...packDates].sort().at(-1) || '';
}

/** Newest articles first, for the "New in the library" list. */
export function recentlyAdded(max = 6): Article[] {
  return [...liveArticles()]
    .sort((x, y) => addedOn(y).localeCompare(addedOn(x)) || x.title.localeCompare(y.title))
    .slice(0, max);
}

export function imgSrc(img: Image, width: '320' | '640' = '640'): string {
  return `${IMG_BASE}/${img.files[width] || img.files['640']}`;
}

/**
 * The picture on a topic's tile: the first kept image from the pack's articles, in the order the pack
 * lists them (so usually the main topic, e.g. "Volcano"). `cover: <article title>` in the pack file
 * picks the article to try first. Pictures without people are preferred. Null means show Jasper.
 */
export function packCover(p: Pack): Image | null {
  const arts = articlesInPack(p.pack);
  const byName = new Map<string, Article>();
  for (const a of arts) for (const n of [a.slug, a.title, a.source.title, ...(a.aliases || [])]) byName.set(n.toLowerCase(), a);
  const ordered: Article[] = [];
  for (const n of [...(p.cover ? [p.cover] : []), ...(p.articles || [])]) {
    const a = byName.get(String(n).toLowerCase());
    if (a && !ordered.includes(a)) ordered.push(a);
  }
  for (const a of arts) if (!ordered.includes(a)) ordered.push(a);
  for (const a of ordered) { const img = a.images.find((i) => !i.has_person); if (img) return img; }
  for (const a of ordered) if (a.images[0]) return a.images[0];
  return null;
}

export function isNew(pack: Pack, days = 14): boolean {
  if (!pack.published_on) return false;
  const age = (Date.now() - Date.parse(pack.published_on)) / 86_400_000;
  return age >= 0 && age <= days;
}

export function wikiName(wiki: string): string {
  return wiki === 'simple' ? 'Simple English Wikipedia' : 'English Wikipedia';
}

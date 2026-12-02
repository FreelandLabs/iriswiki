// All browser behaviour lives here, bundled as one external file (no inline scripts, so the CSP stays strict).
// Nothing is sent anywhere except the optional "Something's wrong" report, which carries no personal data.

const store = {
  get(key: string): string | null {
    try { return localStorage.getItem(key); } catch { return null; }
  },
  set(key: string, value: string) {
    try { localStorage.setItem(key, value); } catch { /* private mode: ignore */ }
  },
};

// ---- Install as an app -----------------------------------------------------------------
// Chrome 138 is the last Chrome for Android 8 and 9, and the app wrapper Chrome installs there
// crashes on launch ("KidzNook has stopped"). Without a manifest, Chrome offers a plain home
// screen shortcut, which works. The reduced user-agent string always says "Android 10", so the
// real version comes from User-Agent Client Hints.
async function androidMajor(): Promise<number | null> {
  if (!/Android/i.test(navigator.userAgent)) return null;
  try {
    const uad = (navigator as any).userAgentData;
    if (uad?.getHighEntropyValues) {
      const { platformVersion } = await uad.getHighEntropyValues(['platformVersion']);
      const n = parseInt(String(platformVersion), 10);
      if (n > 0) return n;
    }
  } catch { /* fall through */ }
  const m = navigator.userAgent.match(/Android (\d+)/);
  return m ? Number(m[1]) : null;
}
(async () => {
  if (document.querySelector('link[rel="manifest"]')) return;
  const major = await androidMajor();
  if (major !== null && major < 10) return;
  const link = document.createElement('link');
  link.rel = 'manifest';
  link.href = '/manifest.webmanifest';
  document.head.appendChild(link);
})();

// ---- Settings: text size and contrast -------------------------------------------------
const SIZES = ['normal', 'large', 'xlarge'];
function applySettings() {
  const size = store.get('iris-size') || 'normal';
  document.documentElement.dataset.size = size;
  const contrast = store.get('iris-contrast');
  if (contrast) document.documentElement.dataset.contrast = contrast;
}
applySettings();

document.querySelectorAll<HTMLButtonElement>('[data-action="size"]').forEach((btn) =>
  btn.addEventListener('click', () => {
    const now = store.get('iris-size') || 'normal';
    const next = SIZES[(SIZES.indexOf(now) + 1) % SIZES.length];
    store.set('iris-size', next);
    applySettings();
  }),
);

// ---- Read aloud (on-device speech, nothing sent to a server) ----------------------------
// Uses the best English voice the device has (Premium/Enhanced/Natural ones sound far less robotic),
// or the one a grown-up picked on the Grown-ups page. Reads one paragraph at a time for natural pauses.
const VOICE_KEY = 'kn-voice';
function englishVoices(): SpeechSynthesisVoice[] {
  if (!('speechSynthesis' in window)) return [];
  return speechSynthesis.getVoices().filter((v) => /^en([-_]|$)/i.test(v.lang));
}
function voiceScore(v: SpeechSynthesisVoice): number {
  const n = v.name;
  let s = 0;
  if (/premium/i.test(n)) s += 60;
  if (/enhanced/i.test(n)) s += 50;
  if (/natural|neural/i.test(n)) s += 45;
  if (/^google/i.test(n)) s += 25;
  if (/\b(ava|samantha|allison|susan|zoe|evan|nathan|joelle|noelle|serena|kate|karen|moira|tessa|aria|jenny)\b/i.test(n)) s += 10;
  if (/novelty|whisper|bad news|good news|bells|boing|bubbles|cellos|jester|organ|superstar|trinoids|zarvox|albert|fred|junior|ralph|wobble|grandma|grandpa|rocko|shelley|flo|eddy|reed|sandy/i.test(n)) s -= 100;
  if (/en[-_]us/i.test(v.lang)) s += 5;
  if (v.localService) s += 3;
  return s;
}
function chooseVoice(): SpeechSynthesisVoice | null {
  const voices = englishVoices();
  const saved = store.get(VOICE_KEY);
  return voices.find((v) => v.name === saved) || [...voices].sort((a, b) => voiceScore(b) - voiceScore(a))[0] || null;
}
function speakParts(parts: string[], onDone: () => void) {
  const synth = window.speechSynthesis;
  const voice = chooseVoice();
  parts.forEach((text, i) => {
    const u = new SpeechSynthesisUtterance(text);
    if (voice) { u.voice = voice; u.lang = voice.lang; }
    u.rate = 0.92;
    u.pitch = 1.08;
    if (i === parts.length - 1) u.onend = onDone;
    synth.speak(u);
  });
}
if ('speechSynthesis' in window) speechSynthesis.getVoices(); // starts loading the voice list early

document.querySelectorAll<HTMLButtonElement>('[data-action="read"]').forEach((btn) => {
  if (!('speechSynthesis' in window)) {
    btn.hidden = true;
    return;
  }
  const reset = () => (btn.textContent = 'Read to me');
  btn.addEventListener('click', () => {
    const synth = window.speechSynthesis;
    if (synth.speaking || synth.pending) {
      synth.cancel();
      reset();
      return;
    }
    const target = document.querySelector<HTMLElement>(btn.dataset.target || '[data-readable]');
    if (!target) return;
    const parts = Array.from(target.querySelectorAll('h1, h2, p, figcaption'))
      .filter((n) => !n.closest('[data-pagefind-ignore]') || n.tagName === 'FIGCAPTION')
      .map((n) => n.textContent?.replace(/\s+/g, ' ').trim())
      .filter((t): t is string => !!t);
    if (!parts.length) return;
    btn.textContent = 'Stop reading';
    speakParts(parts, reset);
  });
});
window.addEventListener('pagehide', () => { if ('speechSynthesis' in window) speechSynthesis.cancel(); });

// Grown-ups page: choose and try the reading voice. Saved on this device only.
document.querySelectorAll<HTMLSelectElement>('select[data-voice-picker]').forEach((select) => {
  const box = select.closest<HTMLElement>('[data-voice-box]');
  if (!('speechSynthesis' in window)) {
    if (box) box.hidden = true;
    return;
  }
  const fill = () => {
    const voices = englishVoices().sort((a, b) => voiceScore(b) - voiceScore(a) || a.name.localeCompare(b.name));
    if (!voices.length) return;
    const current = chooseVoice()?.name;
    select.replaceChildren(
      ...voices.map((v) => {
        const o = document.createElement('option');
        o.value = v.name;
        o.textContent = `${v.name} (${v.lang})${voiceScore(v) >= 40 ? ' – best quality' : ''}`;
        o.selected = v.name === current;
        return o;
      }),
    );
  };
  fill();
  speechSynthesis.addEventListener('voiceschanged', fill);
  select.addEventListener('change', () => store.set(VOICE_KEY, select.value));
  box?.querySelector<HTMLButtonElement>('[data-voice-try]')?.addEventListener('click', () => {
    speechSynthesis.cancel();
    speakParts(["Hi! I'm Jasper. Jerboas hop on their long back legs, like tiny kangaroos."], () => {});
  });
});

// ---- Jasper plays when you point at him (mouse) or tap him (iPad, phones): a random move each time ----
const MOVES = ['hop', 'double', 'twirl', 'ears', 'side', 'hello', 'stretch'];
document.querySelectorAll<SVGElement>('.jasper-play').forEach((el) => {
  let last = '';
  let playing = '';
  const play = () => {
    if (playing) el.classList.remove(`move-${playing}`);
    const choices = MOVES.filter((m) => m !== last);
    const move = choices[Math.floor(Math.random() * choices.length)];
    void el.getBoundingClientRect(); // lets the same element start a new animation straight away
    el.classList.add(`move-${move}`);
    el.dataset.move = move;
    last = playing = move;
  };
  el.addEventListener('mouseenter', () => { if (!playing) play(); });
  el.addEventListener('click', play);
  el.addEventListener('animationend', (e) => {
    if (e.target !== el || !playing) return;
    el.classList.remove(`move-${playing}`);
    playing = '';
  });
});

// ---- Glossary bubbles -------------------------------------------------------------------
let pop: HTMLDivElement | null = null;
function closeGloss() {
  pop?.remove();
  pop = null;
  document.querySelectorAll('.gloss[aria-expanded="true"]').forEach((b) => b.setAttribute('aria-expanded', 'false'));
}
document.addEventListener('click', (e) => {
  const btn = (e.target as HTMLElement).closest<HTMLButtonElement>('.gloss');
  if (!btn) {
    if (!(e.target as HTMLElement).closest('.gloss-pop')) closeGloss();
    return;
  }
  const wasOpen = btn.getAttribute('aria-expanded') === 'true';
  closeGloss();
  if (wasOpen) return;
  pop = document.createElement('div');
  pop.className = 'gloss-pop';
  pop.setAttribute('role', 'status');
  pop.textContent = `${btn.textContent}: ${btn.dataset.def}`;
  document.body.appendChild(pop);
  const r = btn.getBoundingClientRect();
  pop.style.left = `${Math.max(8, Math.min(window.scrollX + r.left, window.scrollX + window.innerWidth - 316))}px`;
  pop.style.top = `${window.scrollY + r.bottom + 8}px`;
  btn.setAttribute('aria-expanded', 'true');
});
document.addEventListener('keydown', (e) => {
  if (e.key === 'Escape') closeGloss();
});

// ---- Random fact ----------------------------------------------------------------------------
document.querySelectorAll<HTMLButtonElement>('[data-random]').forEach((btn) => {
  const out = document.querySelector<HTMLElement>(btn.dataset.random!);
  let facts: { t: string; s: string; u: string }[] = [];
  try { facts = JSON.parse(btn.dataset.facts || '[]'); } catch { /* none */ }
  if (!out || facts.length === 0) {
    btn.hidden = true;
    return;
  }
  let shown = -1;
  const show = () => {
    let i = Math.floor(Math.random() * facts.length);
    if (facts.length > 1 && i === shown) i = (i + 1) % facts.length; // never the same fact twice in a row
    shown = i;
    const f = facts[i];
    out.replaceChildren();
    const p = document.createElement('p');
    p.textContent = f.s + ' ';
    const a = document.createElement('a');
    a.href = f.u;
    a.textContent = `Read about ${f.t}`;
    p.appendChild(a);
    out.appendChild(p);
  };
  out.removeAttribute('aria-live'); // don't announce the first fact on page load
  show();
  out.setAttribute('aria-live', 'polite');
  btn.addEventListener('click', show);
});

// ---- Report a page ---------------------------------------------------------------------------
document.querySelectorAll<HTMLElement>('[data-report]').forEach((box) => {
  const slug = box.dataset.report!;
  const rev = box.dataset.rev || '';
  const msg = box.querySelector<HTMLElement>('.msg');
  box.querySelectorAll<HTMLButtonElement>('button[data-reason]').forEach((btn) =>
    btn.addEventListener('click', async () => {
      box.querySelectorAll('button').forEach((b) => ((b as HTMLButtonElement).disabled = true));
      try {
        const res = await fetch('/api/report', {
          method: 'POST',
          headers: { 'content-type': 'application/json' },
          body: JSON.stringify({ slug, rev, reason: btn.dataset.reason }),
        });
        if (msg) msg.textContent = res.ok ? 'Thank you! A grown-up will take a look.' : 'Jasper could not send that right now. Please tell a grown-up.';
      } catch {
        if (msg) msg.textContent = 'You seem to be offline. Please tell a grown-up.';
      }
    }),
  );
});

// ---- Anonymous view counts and the "Popular right now" list -------------------------------------
// One count per article per visit; only the article's name is sent. Used just to rank "Popular".
function countView(slug: string) {
  const key = `kn-viewed-${slug}`;
  try {
    if (sessionStorage.getItem(key)) return;
    sessionStorage.setItem(key, '1');
  } catch { /* ignore */ }
  fetch('/api/view', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ slug }), keepalive: true })
    .catch(() => { /* offline: skip */ });
}

const popular = document.querySelector<HTMLElement>('[data-popular]');
if (popular) {
  const getJSON = (u: string) => fetch(u).then((r) => (r.ok ? r.json() : null)).catch(() => null);
  Promise.all([getJSON('/api/popular'), getJSON('/articles-index.json'), getJSON('/api/hidden')]).then(([slugs, index, hidden]) => {
    if (!Array.isArray(slugs) || !index || typeof index !== 'object') return;
    const skip = new Set<string>(Array.isArray(hidden) ? hidden : []);
    const list = popular.querySelector('ol')!;
    for (const slug of slugs) {
      if (list.children.length >= 6) break;
      const title = (index as Record<string, string>)[slug];
      if (typeof slug !== 'string' || !title || skip.has(slug)) continue;
      const li = document.createElement('li');
      const a = document.createElement('a');
      a.href = `/a/${encodeURIComponent(slug)}/`;
      a.textContent = title;
      if (slug === popular.dataset.current) a.setAttribute('aria-current', 'page');
      li.appendChild(a);
      list.appendChild(li);
    }
    if (list.children.length >= 2) popular.hidden = false; // too few to be worth showing yet
  });
}

// ---- Pages hidden after reports ------------------------------------------------------------
const article = document.querySelector<HTMLElement>('[data-slug]');
if (article) {
  fetch('/api/hidden', { cache: 'no-store' })
    .then((r) => (r.ok ? r.json() : []))
    .then((hidden: string[]) => {
      if (Array.isArray(hidden) && hidden.includes(article.dataset.slug!)) {
        article.hidden = true;
        document.querySelector<HTMLElement>('[data-checking]')?.removeAttribute('hidden');
      } else countView(article.dataset.slug!);
    })
    .catch(() => { /* offline or no report service: show the page */ });
}

// ---- Grown-up gate: a multiplication or division problem in words ---------------------------
const ONES = ['zero', 'one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine', 'ten', 'eleven', 'twelve',
  'thirteen', 'fourteen', 'fifteen', 'sixteen', 'seventeen', 'eighteen', 'nineteen'];
const TENS = ['', '', 'twenty', 'thirty', 'forty', 'fifty', 'sixty', 'seventy', 'eighty', 'ninety'];
function words(n: number): string {
  if (n < 20) return ONES[n];
  if (n < 100) return TENS[Math.floor(n / 10)] + (n % 10 ? '-' + ONES[n % 10] : '');
  return ONES[Math.floor(n / 100)] + ' hundred' + (n % 100 ? ' and ' + words(n % 100) : '');
}
function newProblem(): { q: string; a: number } {
  const x = 6 + Math.floor(Math.random() * 7);
  const y = 6 + Math.floor(Math.random() * 7);
  return Math.random() < 0.5
    ? { q: `What is ${words(x)} times ${words(y)}?`, a: x * y }
    : { q: `What is ${words(x * y)} divided by ${words(y)}?`, a: x };
}

document.querySelectorAll<HTMLElement>('[data-gate]').forEach((gate) => {
  const content = document.querySelector<HTMLElement>(gate.dataset.gate!);
  if (!content) return;
  const unlock = () => {
    gate.hidden = true;
    content.hidden = false;
    try { sessionStorage.setItem('iris-grownup', '1'); } catch { /* ignore */ }
  };
  try {
    if (sessionStorage.getItem('iris-grownup') === '1') return unlock();
  } catch { /* ignore */ }

  const qEl = gate.querySelector<HTMLElement>('.q')!;
  const out = gate.querySelector<HTMLOutputElement>('output')!;
  const msg = gate.querySelector<HTMLElement>('.msg')!;
  let problem = newProblem();
  let entry = '';
  let wrong = 0;
  let lockedUntil = Number(store.get('iris-gate-lock') || 0);
  const show = () => {
    qEl.textContent = problem.q;
    out.value = entry || ' ';
  };
  show();
  gate.querySelectorAll<HTMLButtonElement>('.keypad button').forEach((b) =>
    b.addEventListener('click', () => {
      if (Date.now() < lockedUntil) {
        msg.textContent = 'Please wait a minute and try again.';
        return;
      }
      const k = b.dataset.key!;
      if (k === 'back') entry = entry.slice(0, -1);
      else if (k === 'ok') {
        if (Number(entry) === problem.a) return unlock();
        wrong += 1;
        entry = '';
        problem = newProblem();
        if (wrong >= 3) {
          wrong = 0;
          lockedUntil = Date.now() + 60_000;
          store.set('iris-gate-lock', String(lockedUntil));
          msg.textContent = 'Too many tries. Please wait one minute.';
        } else msg.textContent = 'Not quite. Here is a new one.';
      } else if (entry.length < 4) entry += k;
      show();
    }),
  );
});

// ---- Ask for a topic (behind the grown-up gate) ------------------------------------------------
// Same rule as the report service: a few plain words, nothing that could be a link, handle or markdown.
const TOPIC_OK = /^[a-z0-9][a-z0-9 ,&'-]{1,59}$/;
function cleanTopic(raw: string): string | null {
  const t = raw.normalize('NFKC').toLowerCase().replace(/[\u2018\u2019]/g, "'").replace(/\s+/g, ' ').trim();
  return TOPIC_OK.test(t) ? t : null;
}
document.querySelectorAll<HTMLFormElement>('form[data-ask]').forEach((form) => {
  const input = form.querySelector<HTMLInputElement>('input[name="topic"]')!;
  const msg = form.querySelector<HTMLElement>('.msg')!;
  const button = form.querySelector<HTMLButtonElement>('button[type="submit"]')!;
  try {
    const carried = sessionStorage.getItem('kn-ask-topic');
    if (carried) input.value = carried.slice(0, 60);
    sessionStorage.removeItem('kn-ask-topic');
  } catch { /* ignore */ }
  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    const topic = cleanTopic(input.value);
    if (!topic) {
      msg.textContent = 'Please use 2 to 60 letters, numbers, spaces, commas, & or -.';
      input.focus();
      return;
    }
    button.disabled = true;
    try {
      const res = await fetch('/api/request', {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({ topic }),
      });
      if (res.ok) {
        msg.textContent = `Thank you! Jasper got your idea: “${topic}”.`;
        input.value = '';
      } else {
        msg.textContent = res.status === 429 ? 'Jasper has lots of ideas to read right now. Please try again another day.' : 'Jasper could not send that right now. Please try again later.';
      }
    } catch {
      msg.textContent = 'You seem to be offline. Please try again later.';
    }
    button.disabled = false;
  });
});

// ---- Suggest a change to a page (behind the grown-up gate) ----------------------------------------
// Same rule as the report service: no links, e-mail addresses or @mentions.
const SUGGEST_BAD = /(https?:|www\.|@|\]\()/i;
document.querySelectorAll<HTMLFormElement>('form[data-suggest]').forEach(async (form) => {
  const slug = new URLSearchParams(location.search).get('a') || '';
  const titleEl = form.querySelector<HTMLElement>('[data-suggest-title]')!;
  const part = form.querySelector<HTMLSelectElement>('select[name="part"]')!;
  const text = form.querySelector<HTMLTextAreaElement>('textarea[name="text"]')!;
  const msg = form.querySelector<HTMLElement>('.msg')!;
  const button = form.querySelector<HTMLButtonElement>('button[type="submit"]')!;
  const back = document.querySelector<HTMLAnchorElement>('[data-suggest-back]');
  let rev = '';
  const index: Record<string, string> = await fetch('/articles-index.json').then((r) => r.json()).catch(() => ({}));
  if (!/^[a-z0-9-]{1,120}$/.test(slug) || !index[slug]) {
    titleEl.textContent = 'not found';
    msg.textContent = 'Please open this from the bottom of the page you want to change.';
    button.disabled = true;
    return;
  }
  titleEl.textContent = index[slug];
  if (back) back.href = `/a/${slug}/`;
  // Offer the page's own sections as the "Which part?" choices.
  try {
    const html = await fetch(`/a/${slug}/`).then((r) => r.text());
    const doc = new DOMParser().parseFromString(html, 'text/html');
    rev = doc.querySelector<HTMLElement>('[data-report]')?.dataset.rev || '';
    const parts = ['The opening', ...[...doc.querySelectorAll('article h2')].map((h) => (h.textContent || '').trim())];
    if (doc.querySelector('article figure')) parts.push('A picture');
    for (const p of parts.filter(Boolean)) part.add(new Option(p.slice(0, 100)));
  } catch { /* "The whole page" still works */ }

  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    const words = text.value.trim();
    if (words.length < 10 || words.length > 1000) {
      msg.textContent = 'Please write between 10 and 1,000 characters.';
      text.focus();
      return;
    }
    if (SUGGEST_BAD.test(words)) {
      msg.textContent = 'Please leave out links, e-mail addresses and @names.';
      text.focus();
      return;
    }
    const kind = form.querySelector<HTMLInputElement>('input[name="kind"]:checked')?.value || 'other';
    button.disabled = true;
    try {
      const res = await fetch('/api/suggest', {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({ slug, rev, kind, part: part.value, text: words }),
      });
      if (res.ok) {
        msg.textContent = 'Thank you! Jasper got your suggestion, and a person will look at it.';
        text.value = '';
      } else {
        msg.textContent = res.status === 429
          ? 'Jasper has lots of suggestions to read today. Please try again tomorrow.'
          : 'Jasper could not send that right now. Please try again later.';
      }
    } catch {
      msg.textContent = 'You seem to be offline. Please try again later.';
    }
    button.disabled = false;
  });
});

// ---- Clear everything (grown-up area) ----------------------------------------------------------
document.querySelectorAll<HTMLButtonElement>('[data-action="clear"]').forEach((btn) =>
  btn.addEventListener('click', async () => {
    try { localStorage.clear(); sessionStorage.clear(); } catch { /* ignore */ }
    if ('caches' in window) for (const k of await caches.keys()) await caches.delete(k);
    if ('serviceWorker' in navigator) for (const r of await navigator.serviceWorker.getRegistrations()) await r.unregister();
    btn.textContent = 'Cleared. Nothing from KidzNook is saved on this device now.';
    btn.disabled = true;
  }),
);

// ---- Offline support ---------------------------------------------------------------------------
if ('serviceWorker' in navigator && location.protocol === 'https:') {
  window.addEventListener('load', () => navigator.serviceWorker.register('/sw.js').catch(() => {}));
}

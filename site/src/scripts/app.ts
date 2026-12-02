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
document.querySelectorAll<HTMLButtonElement>('[data-action="read"]').forEach((btn) => {
  if (!('speechSynthesis' in window)) {
    btn.hidden = true;
    return;
  }
  btn.addEventListener('click', () => {
    const synth = window.speechSynthesis;
    if (synth.speaking) {
      synth.cancel();
      btn.textContent = 'Read to me';
      return;
    }
    const target = document.querySelector<HTMLElement>(btn.dataset.target || '[data-readable]');
    if (!target) return;
    const text = Array.from(target.querySelectorAll('h1, h2, p')).map((n) => n.textContent?.trim()).filter(Boolean).join('. ');
    const utter = new SpeechSynthesisUtterance(text);
    utter.rate = 0.9;
    utter.onend = () => (btn.textContent = 'Read to me');
    btn.textContent = 'Stop reading';
    synth.speak(utter);
  });
});

// ---- Jasper hops when you point at him (hover) or tap him (iPad, phones) --------------------------
document.querySelectorAll<SVGElement>('.jasper-play').forEach((el) => {
  el.addEventListener('click', () => {
    el.classList.remove('is-playing');
    void el.getBoundingClientRect(); // restart the animation on every tap
    el.classList.add('is-playing');
  });
  el.addEventListener('animationend', (e) => {
    if ((e as AnimationEvent).animationName === 'jasper-hop') el.classList.remove('is-playing');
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
  btn.addEventListener('click', () => {
    const f = facts[Math.floor(Math.random() * facts.length)];
    out.replaceChildren();
    const p = document.createElement('p');
    p.textContent = f.s + ' ';
    const a = document.createElement('a');
    a.href = f.u;
    a.textContent = `Read about ${f.t}`;
    p.appendChild(a);
    out.appendChild(p);
  });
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

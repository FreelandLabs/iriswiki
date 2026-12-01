// Loads Pagefind's search box (built after the site, served from /pagefind/). Searches only KidzNook articles.
const el = document.querySelector<HTMLElement>('[data-pagefind-ui]');
if (el) {
  const s = document.createElement('script');
  s.src = '/pagefind/pagefind-ui.js';
  s.onload = () => {
    // @ts-expect-error provided by pagefind-ui.js
    new window.PagefindUI({
      element: '#search',
      showImages: false,
      showSubResults: false,
      resetStyles: false,
      translations: {
        placeholder: 'Search Jasper’s library',
        zero_results: 'Jasper couldn’t find “[SEARCH_TERM]”. Try another word, or pick a topic below.',
      },
    });
    // Connect our visible label to Pagefind's input once it renders.
    const link = (tries = 0) => {
      const input = el.querySelector('input');
      if (input) input.id = 'iris-search';
      else if (tries < 50) requestAnimationFrame(() => link(tries + 1));
    };
    link();
  };
  s.onerror = () => (el.hidden = true);
  document.head.appendChild(s);
}

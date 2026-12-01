import { defineConfig } from 'astro/config';

export default defineConfig({
  site: process.env.PUBLIC_SITE_URL || 'https://example.org',
  trailingSlash: 'always',
  build: {
    format: 'directory',
    inlineStylesheets: 'never',
  },
  vite: {
    build: {
      // Keep every script and asset as its own file so the Content Security Policy can forbid inline scripts.
      assetsInlineLimit: 0,
    },
  },
});

// SPDX-License-Identifier: AGPL-3.0-or-later
const path = require('node:path');

// The repository root, not this directory: the app reads contract/rpg_ai.json, the
// knowledge it shares with the SaaS server, from beside client/. Turbopack resolves nothing
// outside its root, and the standalone output is traced from the same root.
const REPOSITORY_ROOT = path.join(__dirname, '..');

// The prod origin, for prerendered metadata only (the operator, 2026-11-25: SEO and branding keep the build's prod
// values). What works by origin (sign-in, CSP, cookies) reads APP_URI at runtime through zephyrex's publicEnv, so one
// build serves every instance (the operator: "we'll fix that in 77 so we don't need two builds").
const APP_URI = process.env.APP_URI || 'http://localhost:1109';

// Which backend answers /api/v1/*. The UI is the same either way: it only ever
// calls the same-origin /api, so switching variants is a build-time config change.
//   lite (default): the app's own `route.lite.ts` handlers (self-hosted, Next.js only).
//   saas:           server/ (the zephyrex server framework), reached through a proxy.
const VARIANTS = ['lite', 'saas'];
const VARIANT = process.env.RPG_AI_VARIANT || 'lite';
if (!VARIANTS.includes(VARIANT)) {
  throw new Error(`RPG_AI_VARIANT must be one of ${VARIANTS.join(', ')}, got "${VARIANT}"`);
}
const IS_LITE = VARIANT === 'lite';

const DEFAULT_PAGE_EXTENSIONS = ['tsx', 'ts', 'jsx', 'js'];

/** @type {import('next').NextConfig} */
const nextConfig = {
  outputFileTracingRoot: REPOSITORY_ROOT,
  turbopack: { root: REPOSITORY_ROOT },
  // The SaaS proxy to the server waits up to two minutes: starting a campaign copies a whole
  // scenario (the operator, 2026-11-21: Start failed at Next's default 30 s proxy timeout).
  experimental: { proxyTimeout: 120_000 },
  // The VTT's play UI ships as TypeScript source (its package exports src/index.ts).
  transpilePackages: ['@zephyrex/vtt-play'],
  // Lets the e2e suite build beside a running dev server without sharing its output.
  distDir: process.env.NEXT_DIST_DIR || '.next',
  // Self-contained server bundle for the Containerfile's runtime stage and the deploy.
  ...(process.env.NEXT_OUTPUT_STANDALONE ? { output: 'standalone' } : {}),
  // `route.lite.ts` is a route only in the lite build, and `route.saas.ts` (the waitlist) only in the SaaS one.
  pageExtensions: IS_LITE ? ['lite.ts', ...DEFAULT_PAGE_EXTENSIONS] : ['saas.ts', ...DEFAULT_PAGE_EXTENSIONS],
  // Only what may be fixed at build: nothing an instance differs by. The SaaS build's /api/v1/* goes to the server
  // through the framework middleware's runtime proxy (zephyrex.config server.upstreamUrl, RPG_AI_SERVER_URI read at
  // runtime), not a rewrite, which next.config would bake in.
  env: {
    NEXT_PUBLIC_RPG_AI_VARIANT: VARIANT,
    // Prerendered metadata's origin (prod). The middleware's CSP and cookies read the runtime APP_URI.
    NEXT_PUBLIC_APP_URI: APP_URI,
    NEXT_PUBLIC_THEME_DEFAULT_MODE: process.env.DEFAULT_THEME_MODE || 'dark',
  },
};

module.exports = nextConfig;

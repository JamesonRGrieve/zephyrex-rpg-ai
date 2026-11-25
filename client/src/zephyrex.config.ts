// SPDX-License-Identifier: AGPL-3.0-or-later
import { authMagicLinkExtension } from '@zephyrex/auth-magic-link';
import { wikiExtension } from '@zephyrex-rpg/wiki/extension';
import { SettingSystems, vttExtension } from '@zephyrex/vtt-play/extension';
import { createElement } from 'react';
import { oauthConsumerExtension } from 'zephyrex/extensions/oauth_consumer';
import type { ZephyrexClientExtension, ZephyrexConfig } from 'zephyrex';
import { RpgAiLogo } from './brand/RpgAiLogo';
import { useLatestCampaigns } from './features/data/latestCampaigns';

/**
 * Where the wiki's pages live (docs/SUITE.md, Together: rpg-ai composes the wiki, which owns the
 * world). Its pages show when the server lists rpg_core (GET /v1/extension).
 */
const WIKI_BASE = 'w';

/**
 * The wiki and the VTT, composed (docs/SUITE.md). The VTT's pages mount without nav items (the
 * operator, 2026-11-21: "Tables goes under the play area in the campaign/session"; "game systems
 * belongs under settings"): its table lives in the play screen, and each setting shows its game
 * systems.
 */
const wiki = wikiExtension({
  base: WIKI_BASE,
  settingSections: [
    { id: 'game-systems', title: 'Game systems', render: (id: string) => createElement(SettingSystems, { settingId: id }) },
  ],
});
const vtt = vttExtension({ base: 'vtt', nav: false });

/** Where a person works: their chats. `/` is the landing page for visitors. */
export const HOME_PATH = '/play';

/** The app's pages (matched as path prefixes); in the hosted build they need a signed-in person. */
const APP_ROUTES = [
  HOME_PATH,
  `/${WIKI_BASE}`,
  '/vtt',
  '/campaigns',
  '/sandbox',
  '/scenarios',
  '/characters',
  '/lorebooks',
  '/data-bank',
  '/personas',
  '/presets',
  '/models',
  '/regex',
  '/quick-replies',
  '/settings',
];

/**
 * The build edition decides only what the back end can do, never what a page shows. The hosted
 * (saas) build turns on accounts: sign-in through the named identity provider only, or the magic link where none is named. The lite build is one person's app with
 * no accounts. Pages show features by capability (src/features/capabilities.ts).
 *
 * The config is imported on the client (app/Providers.tsx) and by the proxy, so it may carry
 * components (the logo).
 */
const HOSTED = process.env.NEXT_PUBLIC_RPG_AI_VARIANT === 'saas';

const rpgAiExtension: ZephyrexClientExtension = {
  name: 'rpg_ai',
  displayName: 'Zephyrex RPG AI',
  description: 'AI characters and an AI game master that play inside your world and at your table.',
  navItems: [
    // The composed suite (docs/DESIGN.md): scenarios and their campaigns on one page; the world
    // (people, places, lore, files) is the wiki's Worlds; one-on-one chats are the sandbox, last.
    // Characters, lorebooks, the data bank and personas are retired (the wiki owns them).
    { title: 'Campaigns', url: HOME_PATH, useChildren: useLatestCampaigns },
    { title: 'Roleplay Sandbox', url: '/sandbox' },
    // The AI's tuning (the operator, 2026-11-21: not main navigation): under the app's settings.
    {
      title: 'App settings',
      url: '/settings',
      children: [
        { title: 'General', url: '/settings' },
        { title: 'Models', url: '/models' },
        { title: 'Presets', url: '/presets' },
        { title: 'Regex', url: '/regex' },
        { title: 'Quick replies', url: '/quick-replies' },
      ],
    },
  ],
};

const DEFAULT_PORT = 1109;

export const APP_NAME = 'Zephyrex RPG AI';
export const APP_SHORT_NAME = 'RPG AI';
export const APP_DESCRIPTION = 'AI characters and a game master who know your world and roll real dice.';

const OAUTH_PROVIDERS = (process.env.NEXT_PUBLIC_OAUTH_PROVIDERS ?? '')
  .split(',')
  .map((name) => name.trim())
  .filter(Boolean);
const OAUTH_LABEL = process.env.NEXT_PUBLIC_OAUTH_LABEL || 'Zephyrex';

const config: ZephyrexConfig = {
  server: {
    // Same-origin: the browser calls `/api/v1/...` on this app, answered by its own lite handlers
    // or, in the hosted build, proxied to server/ by the framework middleware at runtime (RPG_AI_SERVER_URI).
    baseUrl: '/api',
    ...(HOSTED
      ? { upstreamUrl: process.env.RPG_AI_SERVER_URI || 'http://127.0.0.1:2000' }
      : {
          upstreamUrl: process.env.API_UPSTREAM_URL || `http://127.0.0.1:${process.env.PORT || DEFAULT_PORT}/api`,
          // The lite edition answers /api/v1 with its own route handlers: the middleware's runtime proxy would send them
          // back to itself (client-framework cd1a4894's opt-out); the upstream still serves the session check.
          proxyApi: false,
        }),
  },
  app: {
    name: APP_NAME,
    description: APP_DESCRIPTION,
    logo: RpgAiLogo,
    defaultTheme: (process.env.NEXT_PUBLIC_THEME_DEFAULT_MODE as 'dark' | 'light') ?? 'dark',
    // Never send a signed-in person's email hash to Gravatar: no request leaves for a third party.
    gravatar: false,
  },
  auth: HOSTED
    ? {
        enabled: true,
        authPath: '/user',
        authModes: { basic: false },
        // Sign-in through the operator's identity provider (server ai_chat/SignIn.py), named at build
        // time: NEXT_PUBLIC_OAUTH_PROVIDERS lists the instances, NEXT_PUBLIC_OAUTH_LABEL names the button.
        oauthProviders: OAUTH_PROVIDERS,
        ...(OAUTH_PROVIDERS.length === 0
          ? {}
          : { oauthLabels: Object.fromEntries(OAUTH_PROVIDERS.map((name) => [name, OAUTH_LABEL])) }),
        home: HOME_PATH,
        deletionNote:
          'Your characters, personas, chats, presets and model settings are deleted with your account, and you are signed out.',
        privateRoutes: [...APP_ROUTES, ...(process.env.PRIVATE_ROUTES ?? '').split(',').filter(Boolean)],
      }
    : { enabled: false },
  navItems: [
    {
      title: 'Documentation',
      url: '/docs/privacy',
      children: [{ title: 'Privacy Policy', url: '/docs/privacy' }],
    },
  ],
  // With an identity provider named, it is the only sign-in (the operator, 2026-11-24: "the only sign in option as
  // zephyrex authentik for now"): no magic link, no email or password. Without one (the operator's own instance),
  // the magic link stays.
  extensions: HOSTED
    ? [rpgAiExtension, wiki, vtt, ...(OAUTH_PROVIDERS.length === 0 ? [authMagicLinkExtension] : [oauthConsumerExtension])]
    : [rpgAiExtension, wiki, vtt],
};

export default config;

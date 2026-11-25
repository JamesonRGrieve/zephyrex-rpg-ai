// @vitest-environment node
// SPDX-License-Identifier: AGPL-3.0-or-later
import { NextRequest } from 'next/server';
import { afterEach, describe, expect, it, vi } from 'vitest';

// build77 on dev, 2026-11-25: the matcher kept /api from the middleware, so with the next.config rewrite gone every
// /api/v1 call answered 404. The hosted build's API calls reach the server through the middleware's runtime proxy.
const REWRITE = 'x-middleware-rewrite';

async function proxyFor(variant: 'saas' | 'lite') {
  vi.resetModules();
  vi.stubEnv('NEXT_PUBLIC_RPG_AI_VARIANT', variant);
  vi.stubEnv('RPG_AI_SERVER_URI', 'http://127.0.0.1:2000');
  return (await import('./proxy')).default;
}

describe('proxy', () => {
  afterEach(() => vi.unstubAllEnvs());

  it('sends the hosted build’s API calls to the server at runtime', async () => {
    const proxy = await proxyFor('saas');
    const response = await proxy(new NextRequest('https://rpg.example/api/v1/extension?x=1'));
    expect(response.headers.get(REWRITE)).toBe('http://127.0.0.1:2000/v1/extension?x=1');
  });

  it('leaves the lite edition’s API calls to its own route handlers', async () => {
    const proxy = await proxyFor('lite');
    const response = await proxy(new NextRequest('https://rpg.example/api/v1/extension'));
    expect(response.headers.get(REWRITE)).toBeNull();
  });

  it('lets the API through the matcher', async () => {
    const { config } = await import('./proxy');
    expect(config.matcher).toEqual(expect.arrayContaining(['/api/v1/:path*', '/api/graphql']));
  });
});

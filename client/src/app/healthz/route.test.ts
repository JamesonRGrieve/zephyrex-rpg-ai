// @vitest-environment node
// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it } from 'vitest';
import { config } from '../../proxy';
import { GET } from './route';

describe('GET /healthz', () => {
  it('answers 204 with no body and nothing cached', async () => {
    const response = GET();
    expect(response.status).toBe(204);
    expect(response.headers.get('cache-control')).toBe('no-store');
    expect(await response.text()).toBe('');
  });

  it('is outside the auth proxy, which still covers the app pages', () => {
    // The page pattern (the last; the API paths come first for the hosted build's runtime proxy).
    const pages = config.matcher.at(-1) ?? '';
    const pattern = new RegExp(`^${pages}$`);
    expect(pattern.test('/healthz')).toBe(false);
    expect(pattern.test('/play')).toBe(true);
    expect(config.matcher.some((one) => one.includes('healthz') && !one.includes('?!'))).toBe(false);
  });
});

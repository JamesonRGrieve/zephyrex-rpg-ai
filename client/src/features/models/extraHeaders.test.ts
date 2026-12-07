// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it } from 'vitest';
import { extraHeadersProblem, readExtraHeaders, storedExtraHeaders, withExtraHeaders } from './extraHeaders';

describe('extra request headers', () => {
  it('keeps text headers and never the app’s own', () => {
    // Self Hosted AI, 2026-12-07: bifrost's x-bf-passthrough-extra-params, set per endpoint.
    expect(extraHeadersProblem({ 'x-bf-passthrough-extra-params': 'true' })).toBeNull();
    expect(extraHeadersProblem([])).toBe('Extra request headers are a JSON object');
    expect(extraHeadersProblem({ Authorization: 'Bearer x' })).toBe("Extra request headers can't set Authorization");
    expect(extraHeadersProblem({ 'x-n': 1 })).toBe('Each extra request header is a name and a text value');
  });

  it('adds them to a request under the app’s own', () => {
    const app = { 'Content-Type': 'application/json', Authorization: 'Bearer k' };
    const merged = withExtraHeaders(app, { 'x-bf-passthrough-extra-params': 'true', authorization: 'Bearer stolen' });
    expect(merged).toEqual({ 'x-bf-passthrough-extra-params': 'true', ...app });
    expect(withExtraHeaders(app, undefined)).toEqual(app);
  });

  it('reads typed and stored headers', () => {
    expect(readExtraHeaders('')).toEqual({ value: {} });
    expect(readExtraHeaders('nope')).toEqual({ problem: 'Extra request headers must be valid JSON' });
    expect(storedExtraHeaders('{"x-a": "1"}')).toEqual({ 'x-a': '1' });
    expect(storedExtraHeaders('{"Host": "x"}')).toEqual({});
    expect(storedExtraHeaders(null)).toEqual({});
  });
});

// SPDX-License-Identifier: AGPL-3.0-or-later
import { afterEach, describe, expect, it, vi } from 'vitest';
import { clock, requestTimeline, timedFetch, timeStep, type TimedRequest } from './requestTimeline';

// The operator, 2026-11-26: "We need ms timestamps for everything for debugging ... Dispatch and response, and how
// things are being ordered."
const ORIGIN = 'https://rpg.example';

describe('requestTimeline', () => {
  afterEach(() => {
    requestTimeline.clear();
    vi.useRealTimers();
  });

  it('times a request from dispatch to its headers and its body’s end', async () => {
    const original = vi.fn(async () => new Response('{"ok":true}', { status: 200 }));
    const fetched = timedFetch(original as unknown as typeof fetch, ORIGIN);
    const response = await fetched(`${ORIGIN}/api/v1/ai_chat/needs_roll?x=1`, { method: 'post' });
    expect(await response.json()).toEqual({ ok: true });
    const [entry] = requestTimeline.snapshot() as TimedRequest[];
    expect(entry).toMatchObject({ kind: 'request', method: 'POST', path: '/api/v1/ai_chat/needs_roll?x=1', status: 200 });
    expect(entry.headersAt).not.toBeNull();
    expect(entry.endedAt).not.toBeNull();
    expect(entry.dispatchedAt).toBeLessThanOrEqual(entry.headersAt ?? 0);
    expect(entry.headersAt ?? 0).toBeLessThanOrEqual(entry.endedAt ?? 0);
  });

  it.each([204, 205, 304])(
    'passes a %i on as it came, though the browser gave it a body stream (a Response with one throws)',
    async (status) => {
      // The build82 suite, 2026-11-26: the turn's 204 came with a body stream, was rebuilt, threw, and the page's post
      // settled as nothing, so the turn the server ran and saved was never shown.
      const answered = {
        status,
        statusText: '',
        type: 'basic',
        ok: status < 300,
        body: new ReadableStream<Uint8Array>(),
        headers: new Headers(),
      } as unknown as Response;
      const fetched = timedFetch((async () => answered) as unknown as typeof fetch, ORIGIN);
      const response = await fetched(`${ORIGIN}/api/v1/ai_chat/turn`, { method: 'POST' });
      expect(response).toBe(answered);
      expect(requestTimeline.snapshot()[0]).toMatchObject({ kind: 'request', status, error: null });
      expect((requestTimeline.snapshot()[0] as TimedRequest).endedAt).not.toBeNull();
    },
  );

  it('keeps a failed request with its error, and passes the failure on', async () => {
    const fetched = timedFetch((async () => Promise.reject(new Error('offline'))) as unknown as typeof fetch, ORIGIN);
    await expect(fetched('/api/v1/chat')).rejects.toThrow('offline');
    expect(requestTimeline.snapshot()[0]).toMatchObject({ kind: 'request', status: null, error: 'offline' });
  });

  it('lists steps and requests in the order they started', async () => {
    const fetched = timedFetch((async () => new Response(null, { status: 204 })) as unknown as typeof fetch, ORIGIN);
    const done = timeStep('Checking for a fight');
    await fetched('/api/v1/ai_chat/combat_check', { method: 'POST' });
    done();
    const kinds = requestTimeline.snapshot().map((one) => (one.kind === 'step' ? one.label : one.path));
    expect(kinds).toEqual(['Checking for a fight', '/api/v1/ai_chat/combat_check']);
    expect(requestTimeline.snapshot()[0]).toMatchObject({ kind: 'step', endedAt: expect.any(Number) });
  });

  it('shows a time to the millisecond', () => {
    expect(clock(new Date(2026, 10, 26, 1, 2, 3, 45).getTime())).toBe('01:02:03.045');
  });
});

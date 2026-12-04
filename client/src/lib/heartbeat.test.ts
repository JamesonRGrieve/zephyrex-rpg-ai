// @vitest-environment node
// SPDX-License-Identifier: AGPL-3.0-or-later
/** A quiet stream is kept alive (lib/heartbeat.ts, the server's heartbeat_lines). */
import { afterEach, describe, expect, it, vi } from 'vitest';
import { KEEPALIVE, withHeartbeat } from './heartbeat';

afterEach(() => {
  vi.useRealTimers();
});

describe('withHeartbeat', () => {
  it('passes a quick stream through with no beat', async () => {
    async function* quick(): AsyncGenerator<string> {
      yield 'a';
      yield 'b';
    }
    const seen: string[] = [];
    for await (const piece of withHeartbeat(quick(), 'beat', 1000)) seen.push(piece);
    expect(seen).toEqual(['a', 'b']);
  });

  it('beats for each quiet interval, never dropping the pending piece', async () => {
    vi.useFakeTimers();
    let release: (value: string) => void = () => undefined;
    async function* slow(): AsyncGenerator<string> {
      yield 'first';
      yield await new Promise<string>((resolve) => {
        release = resolve;
      });
    }
    const stream = withHeartbeat(slow(), 'beat', 1000);
    expect(await stream.next()).toEqual({ value: 'first', done: false });
    const beat1 = stream.next();
    await vi.advanceTimersByTimeAsync(1000);
    expect(await beat1).toEqual({ value: 'beat', done: false });
    const beat2 = stream.next();
    await vi.advanceTimersByTimeAsync(1000);
    expect(await beat2).toEqual({ value: 'beat', done: false });
    const late = stream.next();
    release('late');
    expect(await late).toEqual({ value: 'late', done: false });
    expect(await stream.next()).toEqual({ value: undefined, done: true });
  });

  it('ends the source when the stream is cancelled', async () => {
    let ended = false;
    async function* endless(): AsyncGenerator<string> {
      try {
        for (;;) yield 'x';
      } finally {
        ended = true;
      }
    }
    const stream = withHeartbeat(endless(), 'beat', 1000);
    await stream.next();
    await stream.return(undefined);
    expect(ended).toBe(true);
  });

  it('is an SSE comment the page reads as a heartbeat', () => {
    expect(new TextDecoder().decode(KEEPALIVE)).toBe(': keepalive\n\n');
  });
});

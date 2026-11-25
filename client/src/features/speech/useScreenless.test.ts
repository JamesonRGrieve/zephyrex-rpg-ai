// SPDX-License-Identifier: AGPL-3.0-or-later
import { act, renderHook } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { type ScreenlessDeps, useScreenless } from './useScreenless';

// The operator, 2026-11-25: "Once the campaign starts it should speak the campaign, and on the users turn it should
// listen and then parse, and repeat." A whole screenless round, with fake speech, listening, sorting and sending.
function fakes(overrides: Partial<ScreenlessDeps> = {}) {
  const said: string[] = [];
  const sent: { phrase: string; items: readonly { kind: string; text: string }[] }[] = [];
  let hear: ((text: string) => void) | null = null;
  let readingNow = false;
  const deps: ScreenlessDeps = {
    enabled: true,
    roundRunning: false,
    reading: () => readingNow,
    readingDone: 0,
    say: (text, done) => {
      said.push(text);
      done();
    },
    listen: (heard) => {
      hear = heard;
      return () => {
        hear = null;
      };
    },
    sortTurn: async () => [
      { kind: 'do', text: 'kneels by the fire' },
      { kind: 'say', text: 'We found her diary.' },
    ],
    send: (phrase, items) => sent.push({ phrase, items }),
    repeat: vi.fn(),
    settleMs: 100,
    ...overrides,
  };
  return {
    deps,
    said,
    sent,
    speak: (text: string) => hear?.(text),
    listening: () => hear !== null,
    setReading: (on: boolean) => {
      readingNow = on;
    },
  };
}

describe('useScreenless', () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it('reads, asks, hears, reads back, sends, waits out the round and its reading, then asks again', async () => {
    const f = fakes();
    const { result, rerender } = renderHook((deps: ScreenlessDeps) => useScreenless(deps), { initialProps: f.deps });
    expect(result.current.phase).toBe('reading');
    // Nothing is being read: after a moment, the person's turn.
    await act(async () => vi.advanceTimersByTime(150));
    expect(f.said).toEqual(['Your turn.']);
    expect(result.current.phase).toBe('listening');
    expect(f.listening()).toBe(true);
    // The turn heard is sorted, read back, and sent.
    await act(async () => f.speak('I kneel by the fire and tell her we found her diary'));
    expect(f.said.at(-1)).toBe('You kneel by the fire. You say: We found her diary.');
    expect(f.sent).toHaveLength(1);
    expect(result.current.phase).toBe('sent');
    // Never asked again before the round has run: no round yet, nothing asked however long.
    await act(async () => vi.advanceTimersByTime(1000));
    expect(f.said.filter((one) => one === 'Your turn.')).toHaveLength(1);
    // The round runs, then ends; its lines are read; only then the next turn.
    rerender({ ...f.deps, roundRunning: true });
    expect(result.current.phase).toBe('round');
    f.setReading(true);
    rerender({ ...f.deps, roundRunning: false });
    expect(result.current.phase).toBe('reading');
    await act(async () => vi.advanceTimersByTime(500));
    expect(f.said.filter((one) => one === 'Your turn.')).toHaveLength(1);
    f.setReading(false);
    rerender({ ...f.deps, roundRunning: false, readingDone: 1 });
    await act(async () => vi.advanceTimersByTime(150));
    expect(f.said.filter((one) => one === 'Your turn.')).toHaveLength(2);
    expect(f.listening()).toBe(true);
  });

  it('hears the commands: repeat reads again, help says what to say, stop listening pauses until a key', async () => {
    const f = fakes();
    const { result } = renderHook((deps: ScreenlessDeps) => useScreenless(deps), { initialProps: f.deps });
    await act(async () => vi.advanceTimersByTime(150));
    await act(async () => f.speak('repeat'));
    expect(f.deps.repeat).toHaveBeenCalledTimes(1);
    expect(result.current.phase).toBe('reading');
    await act(async () => vi.advanceTimersByTime(150));
    await act(async () => f.speak('help'));
    expect(f.said.some((one) => one.startsWith('On your turn'))).toBe(true);
    await act(async () => f.speak('stop listening'));
    expect(result.current.phase).toBe('paused');
    expect(f.listening()).toBe(false);
    expect(f.sent).toHaveLength(0);
    await act(async () => window.dispatchEvent(new KeyboardEvent('keydown', { key: ' ' })));
    expect(f.listening()).toBe(true);
  });

  it('sends the phrase itself when it can not be sorted, and asks again when nothing was heard', async () => {
    const f = fakes({ sortTurn: async () => [] });
    renderHook((deps: ScreenlessDeps) => useScreenless(deps), { initialProps: f.deps });
    await act(async () => vi.advanceTimersByTime(150));
    await act(async () => f.speak(''));
    expect(f.said.filter((one) => one === 'Your turn.')).toHaveLength(2);
    await act(async () => f.speak('open the door'));
    expect(f.said.at(-1)).toBe('You open the door');
    expect(f.sent).toEqual([{ phrase: 'open the door', items: [] }]);
  });
});

// @vitest-environment node
// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * Lite's asynchronous turns (lib/turns.ts) on their own registry, with a stub reply in place of the model: a begin
 * answers at once, a follower reads the whole reply from 0 whenever it comes, hanging up changes nothing, stop ends it
 * with the server's stopped frame, and one turn runs per chat. Every begin says the page saves the reply.
 */
import { createDetachedStreams } from '@zephyrex/lite';
import { NextRequest } from 'next/server';
import { describe, expect, it } from 'vitest';
import { event, type ReadyReply } from '~/lib/generate';
import { turnRoutes } from '~/lib/turns';

const decoder = new TextDecoder();

function request(path: string, body?: unknown): NextRequest {
  return new NextRequest(`http://localhost/api${path}`, {
    method: body === undefined ? 'GET' : 'POST',
    headers: { 'Content-Type': 'application/json' },
    ...(body === undefined ? {} : { body: JSON.stringify(body) }),
  });
}

/** A reply of `pieces`, each released by `gate` when given one, else at once; the run's signal is recorded. */
function stubReply(pieces: string[], gate?: Promise<void>, seen?: { signal?: AbortSignal }): () => Promise<ReadyReply> {
  return async () => ({
    ask: async (signal) => {
      if (seen) seen.signal = signal;
      return new ReadableStream<Uint8Array>();
    },
    async *frames(_upstream, signal) {
      for (const piece of pieces) {
        if (gate !== undefined) await gate;
        if (signal.aborted) return;
        yield event('delta', { text: piece });
      }
      yield event('done', { dropped: 0 });
    },
    current: () => null,
  });
}

/** The whole event stream as text, read to its end. */
async function readAll(response: Response): Promise<string> {
  const reader = (response.body as ReadableStream<Uint8Array>).getReader();
  let text = '';
  for (;;) {
    const { done, value } = await reader.read();
    if (done) return text;
    text += decoder.decode(value);
  }
}

const begin = (chatId: string) => request('/v1/ai_chat/turn', { generate: { chat_id: chatId } });
const follow = (chatId: string, start = 0) => request(`/v1/ai_chat/turn_stream?chat_id=${chatId}&start=${start}`);

describe('lite turns', () => {
  it('answers a begin at once and replays the whole reply to a follower from 0', async () => {
    const turns = turnRoutes(createDetachedStreams(), stubReply(['Aye, ', 'captain.']));
    const begun = await turns.begin(begin('c1'));
    expect(begun.status).toBe(204);
    expect(begun.headers.get('X-Server-Saves')).toBe('false');
    const text = await readAll(await turns.follow(follow('c1')));
    expect(text).toContain('"text":"Aye, "');
    expect(text).toContain('"text":"captain."');
    expect(text).toContain('event: done');
  });

  it('runs on when its follower hangs up, and a reconnect from 0 gets it all', async () => {
    let release = () => {};
    const gate = new Promise<void>((resolve) => {
      release = resolve;
    });
    const seen: { signal?: AbortSignal } = {};
    const turns = turnRoutes(createDetachedStreams(), stubReply(['One. ', 'Two.'], gate, seen));
    await turns.begin(begin('c2'));
    const first = await turns.follow(follow('c2'));
    await (first.body as ReadableStream<Uint8Array>).cancel();
    expect(seen.signal?.aborted).toBe(false);
    release();
    const text = await readAll(await turns.follow(follow('c2')));
    expect(text).toContain('"text":"One. "');
    expect(text).toContain('"text":"Two."');
  });

  it("stops on its own request, ending with the server's stopped frame", async () => {
    const turns = turnRoutes(createDetachedStreams(), stubReply(['never'], new Promise<void>(() => {})));
    await turns.begin(begin('c3'));
    const stopped = await turns.stop(request('/v1/ai_chat/turn_stop', { turn_stop: { chat_id: 'c3' } }));
    expect(await stopped.json()).toEqual({ turn_stop: { chat_id: 'c3', stopped: true } });
    const text = await readAll(await turns.follow(follow('c3')));
    expect(text).toContain('"stopped":true');
    expect(text).not.toContain('never');
  });

  it('runs one turn per chat: a second begin is 409, still saying the page saves', async () => {
    const turns = turnRoutes(createDetachedStreams(), stubReply(['held'], new Promise<void>(() => {})));
    expect((await turns.begin(begin('c4'))).status).toBe(204);
    const again = await turns.begin(begin('c4'));
    expect(again.status).toBe(409);
    expect(again.headers.get('X-Server-Saves')).toBe('false');
    expect((await turns.begin(begin('c5'))).status).toBe(204);
  });

  it('has no stream for a chat without a turn, and refuses a start that is not a whole number', async () => {
    const turns = turnRoutes(createDetachedStreams(), stubReply([]));
    expect((await turns.follow(follow('none'))).status).toBe(404);
    await turns.begin(begin('c6'));
    expect((await turns.follow(request('/v1/ai_chat/turn_stream?chat_id=c6&start=x'))).status).toBe(422);
  });

  it("says a failed run's reason as its last frame", async () => {
    const failing = async (): Promise<ReadyReply> => ({
      ask: async () => {
        throw new Error('connection refused');
      },
      // eslint-disable-next-line require-yield
      async *frames() {
        return;
      },
      current: () => null,
    });
    const turns = turnRoutes(createDetachedStreams(), failing);
    await turns.begin(begin('c7'));
    expect(await readAll(await turns.follow(follow('c7')))).toContain('The model stopped mid-reply');
  });
});

// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * Fully asynchronous turns in lite (the operator, 2026-11-23: "Send makes two requests. One posts the turn and returns
 * at once; the server processes it entirely on its own. The other subscribes to its stream; dropping that
 * subscription has no effect on the server's work, and on reconnecting the result is there. Stop is its own request
 * that interrupts the server."): the twin of the server's Turns.py in-process path, in the routes useReply speaks.
 *
 * - `POST /v1/ai_chat/turn` (`{ generate }`): the reply made ready (lib/generate.ts readyReply), then run on its own in
 *   @zephyrex/lite's detached streams, never on the request's signal; 204 at once, 409 while the chat has one running.
 * - `GET /v1/ai_chat/turn_stream?chat_id=&start=`: its frames from `start` (0 replays the whole reply), then live, a
 *   keepalive in each quiet spell; 404 when the chat has none.
 * - `POST /v1/ai_chat/turn_stop` (`{ turn_stop: { chat_id } }`): the run interrupted; `{ turn_stop: { chat_id, stopped } }`.
 *
 * One turn per person and chat; a finished one is kept 15 minutes for a late reconnect. Lite saves the reply itself
 * (lib/liteTurnSave.ts, step B), before its `done`, with a `saved` frame naming its lines; a flagged reply is saved
 * nowhere, and a stopped one keeps what it wrote, as the server's turn does.
 */
import { ApiError, apiErrorResponse, detachedStreams, type DetachedStreams, localOwner, notFound } from '@zephyrex/lite';
import type { NextRequest } from 'next/server';
import { event, type LiteTurn, MODEL_TIMED_OUT, type ReadyReply, readyReply, SSE_HEADERS, timedOut } from '~/lib/generate';
import type { OutputFlag } from '~/features/chat/outputFlags';
import { saveLiteTurn } from '~/lib/liteTurnSave';

/** The last frame of a turn that was stopped: the server's own (Turns.py's on_stop). */
const STOPPED = event('done', { stopped: true, dropped: 0 });

/** The turn's key: its owner's and its chat's. */
function keyOf(ownerId: string, chatId: string): string {
  return `${ownerId}\u0000${chatId}`;
}

/** A chat id from a field, or the framework's 422. */
function chatIdOf(value: unknown): string {
  if (typeof value !== 'string' || value === '') throw new ApiError(422, 'A chat_id is required');
  return value;
}

export function turnRoutes(
  streams: DetachedStreams = detachedStreams,
  prepare: (nextRequest: NextRequest) => Promise<ReadyReply> = readyReply,
  save: (turn: LiteTurn, told: string, flags?: OutputFlag[] | null) => AsyncGenerator<Uint8Array> = saveLiteTurn,
) {
  async function begin(nextRequest: NextRequest): Promise<Response> {
    try {
      const owner = localOwner(nextRequest);
      // The body is read twice: its chat here, the whole request by readyReply.
      const envelope: unknown = await nextRequest
        .clone()
        .json()
        .catch(() => null);
      const chatId = chatIdOf(Reflect.get(Object(Reflect.get(Object(envelope), 'generate')), 'chat_id'));
      const key = keyOf(owner.id, chatId);
      if (streams.now(key)?.done === false)
        throw new ApiError(409, { message: 'A turn is already running on this chat', code: 'turn_running' });
      // Refusals (an unknown chat, a paused table, no model) answer this request, before anything runs.
      const ready = await prepare(nextRequest);
      const id = streams.begin(
        key,
        async function* run(signal) {
          const upstream = await ready.ask(signal);
          let kept = false;
          const keep = (told: string, flags?: OutputFlag[] | null) => {
            kept = true;
            return save(ready.turn, told, flags);
          };
          try {
            yield* ready.frames(upstream, signal, keep);
          } finally {
            await ready.current()?.return(undefined);
            // Stopped, it keeps what it wrote (the server's turn does: "the stop button broke continuity", Konnor's
            // play, 2026-11-25), saying nothing more; the page finds the line under its leaf.
            if (signal.aborted && !kept && ready.told().trim() !== '')
              for await (const _frame of save(ready.turn, ready.told())) void _frame;
          }
        },
        {
          onStop: STOPPED,
          onError: (error) => event('error', { detail: timedOut(error) ? MODEL_TIMED_OUT : 'The model stopped mid-reply' }),
        },
      );
      if (id === null) throw new ApiError(409, { message: 'A turn is already running on this chat', code: 'turn_running' });
      return new Response(null, { status: 204 });
    } catch (error) {
      return apiErrorResponse(error);
    }
  }

  async function follow(nextRequest: NextRequest): Promise<Response> {
    try {
      const owner = localOwner(nextRequest);
      const query = nextRequest.nextUrl.searchParams;
      const chatId = chatIdOf(query.get('chat_id'));
      const raw = query.get('start') ?? '0';
      if (!/^\d+$/u.test(raw)) throw new ApiError(422, 'start must be a whole number');
      const body = streams.follow(keyOf(owner.id, chatId), Number(raw));
      if (body === null) throw notFound('Turn');
      return new Response(body, { headers: { ...SSE_HEADERS, 'X-Accel-Buffering': 'no' } });
    } catch (error) {
      return apiErrorResponse(error);
    }
  }

  async function stop(nextRequest: NextRequest): Promise<Response> {
    try {
      const owner = localOwner(nextRequest);
      const envelope: unknown = await nextRequest.json().catch(() => null);
      const chatId = chatIdOf(Reflect.get(Object(Reflect.get(Object(envelope), 'turn_stop')), 'chat_id'));
      const stopped = streams.stop(keyOf(owner.id, chatId));
      return Response.json({ turn_stop: { chat_id: chatId, stopped } });
    } catch (error) {
      return apiErrorResponse(error);
    }
  }

  return { begin, follow, stop };
}

export const turns = turnRoutes();

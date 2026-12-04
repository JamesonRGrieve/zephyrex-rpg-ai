// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * A stream kept alive through a long pause: a keepalive comment (`: keepalive`) for each interval that brings nothing,
 * the twin of the server's heartbeat_lines / heartbeat_iter (ai_chat/BLL_AI_Chat.py, HEARTBEAT_SECONDS). A thinking
 * model, or a long prompt read before its first token, says nothing for minutes; a proxy closes a quiet stream, and the
 * page (features/chat/replyStream.ts) reads the comment as a heartbeat.
 */

/** Seconds between keepalives, as the server's HEARTBEAT_SECONDS. */
export const HEARTBEAT_MS = 10_000;

/** The keepalive: an SSE comment, which no event reader takes for an event. */
export const KEEPALIVE = new TextEncoder().encode(': keepalive\n\n');

/**
 * The source's pieces in order, with `beat` for each `intervalMs` that brings none. The pending read is never dropped:
 * a beat only fills the wait. Ending early (a cancelled stream) ends the source too.
 */
export async function* withHeartbeat<T>(source: AsyncIterator<T>, beat: T, intervalMs = HEARTBEAT_MS): AsyncGenerator<T> {
  const quiet = Symbol('quiet');
  let finished = false;
  try {
    for (;;) {
      const next = source.next();
      for (;;) {
        let timer: ReturnType<typeof setTimeout> | undefined;
        const waited = new Promise<typeof quiet>((resolve) => {
          timer = setTimeout(() => resolve(quiet), intervalMs);
        });
        const first = await Promise.race([next, waited]).finally(() => clearTimeout(timer));
        if (first === quiet) {
          yield beat;
          continue;
        }
        if (first.done === true) {
          finished = true;
          return;
        }
        yield first.value;
        break;
      }
    }
  } finally {
    if (!finished) await source.return?.(undefined);
  }
}

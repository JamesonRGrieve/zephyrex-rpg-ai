// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * Every request the page makes and every step of a round, with millisecond timestamps (the operator, 2026-11-26: "We
 * need ms timestamps for everything for debugging so we can see exactly how long each request takes. Dispatch and
 * response, and how things are being ordered").
 *
 * A request: when it was dispatched, when its response headers came back, and when its body ended (a streamed reply's
 * first output and its end), its status, or the error it failed with. A step: a round's labelled wait (ChatView's
 * `during`), when it started and ended. One list, in the order things started.
 */

export interface TimedRequest {
  kind: 'request';
  id: number;
  method: string;
  /** The URL's path and query (same-origin), or the whole URL. */
  path: string;
  dispatchedAt: number;
  headersAt: number | null;
  endedAt: number | null;
  status: number | null;
  error: string | null;
}

export interface TimedStep {
  kind: 'step';
  id: number;
  label: string;
  startedAt: number;
  endedAt: number | null;
}

export type TimelineEntry = TimedRequest | TimedStep;

/** Epoch milliseconds, at the clock's best resolution, rounded to the millisecond. */
export function nowMs(): number {
  return Math.round(performance.timeOrigin + performance.now());
}

/** A wall-clock time to the millisecond, as HH:MM:SS.mmm in the viewer's time zone. */
export function clock(ms: number): string {
  const at = new Date(ms);
  const two = (n: number) => String(n).padStart(2, '0');
  return `${two(at.getHours())}:${two(at.getMinutes())}:${two(at.getSeconds())}.${String(at.getMilliseconds()).padStart(3, '0')}`;
}

/**
 * How many of the latest entries are kept (build97's Tavern Start run, 2026-12-04: the list grew by every request of a
 * whole session, was copied on every change, and the play page's tab crashed after about an hour, "Target crashed").
 * The timeline is for seeing a round's timing; a session's whole history is the server's request log.
 */
const KEPT_ENTRIES = 500;

let entries: readonly TimelineEntry[] = [];
let nextId = 1;
const listeners = new Set<() => void>();

function publish(): void {
  for (const listener of listeners) listener();
}

/** An entry added, the oldest let go once there are more than KEPT_ENTRIES. */
function add(entry: TimelineEntry): void {
  entries =
    entries.length >= KEPT_ENTRIES ? [...entries.slice(entries.length - KEPT_ENTRIES + 1), entry] : [...entries, entry];
  publish();
}

function change(id: number, patch: Partial<TimedRequest> | Partial<TimedStep>): void {
  const at = entries.findIndex((one) => one.id === id);
  // Let go already, or never added: nothing to change.
  if (at === -1) return;
  const next = entries.slice();
  next[at] = { ...entries[at], ...patch } as TimelineEntry;
  entries = next;
  publish();
}

export const requestTimeline = {
  subscribe(listener: () => void): () => void {
    listeners.add(listener);
    return () => listeners.delete(listener);
  },
  snapshot(): readonly TimelineEntry[] {
    return entries;
  },
  clear(): void {
    entries = [];
    publish();
  },
};

/** Marks a step's start; the returned function marks its end. */
export function timeStep(label: string): () => void {
  const id = nextId++;
  add({ kind: 'step', id, label, startedAt: nowMs(), endedAt: null });
  return () => change(id, { endedAt: nowMs() });
}

function pathOf(input: RequestInfo | URL, origin: string): string {
  const raw = typeof input === 'string' ? input : input instanceof URL ? input.href : input.url;
  try {
    const url = new URL(raw, origin);
    return url.origin === origin ? `${url.pathname}${url.search}` : url.href;
  } catch {
    return raw;
  }
}

/**
 * Statuses that never carry a body (the Fetch standard's null body statuses): a Response built with a body and one of
 * them throws. A browser can still hand back a body stream for one (the build82 suite, 2026-11-26: every turn's 204,
 * rebuilt here, threw; the page's post settled as nothing and the turn the server ran and saved was never shown).
 */
const NULL_BODY_STATUSES = new Set([101, 103, 204, 205, 304]);

/** A response whose body's end is marked; the response itself as it came when its body can't be followed. */
function followed(response: Response, ended: () => void): Response {
  if (
    response.body === null ||
    response.type === 'opaque' ||
    NULL_BODY_STATUSES.has(response.status) ||
    response.status < 200 ||
    response.status > 599
  ) {
    ended();
    return response;
  }
  const body = response.body.pipeThrough(
    new TransformStream<Uint8Array, Uint8Array>({
      flush() {
        ended();
      },
    }),
  );
  return new Response(body, { status: response.status, statusText: response.statusText, headers: response.headers });
}

/** Wraps a fetch so every request it makes is timed. */
export function timedFetch(original: typeof fetch, origin: string): typeof fetch {
  return async (input, init) => {
    const id = nextId++;
    const method = (init?.method ?? (input instanceof Request ? input.method : 'GET')).toUpperCase();
    add({
      kind: 'request',
      id,
      method,
      path: pathOf(input, origin),
      dispatchedAt: nowMs(),
      headersAt: null,
      endedAt: null,
      status: null,
      error: null,
    });
    try {
      const response = await original(input, init);
      change(id, { headersAt: nowMs(), status: response.status });
      return followed(response, () => change(id, { endedAt: nowMs() }));
    } catch (error) {
      change(id, { endedAt: nowMs(), error: error instanceof Error ? error.message : String(error) });
      throw error;
    }
  };
}

let installed = false;

/** Times every fetch the page makes from now on (once per page). */
export function installRequestTimeline(target: typeof globalThis = globalThis): void {
  if (installed || typeof target.fetch !== 'function') return;
  installed = true;
  target.fetch = timedFetch(target.fetch.bind(target), target.location?.origin ?? 'http://localhost');
}

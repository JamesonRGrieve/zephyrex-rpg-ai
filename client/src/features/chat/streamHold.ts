// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * A reply's stream, held on the page after it ends until its saved lines show (ChatView): never beside them.
 */
import type { TreeMessage } from './branch';

export interface StreamHold {
  /** The list as it stood when the stream ended. */
  list: unknown;
  /** The line the reply was written under. */
  parentId: string | null;
  /** Every line listed when the reply began. */
  known: ReadonlySet<string>;
}

/**
 * Whether a held stream still shows: only while the list is the one it was held against and lists no new line under
 * the reply's parent. The operator, 2026-12-05 ("What's with these doubles? They disappear eventually"): the room's
 * sync read the list with the saved lines before the stream ended, the next read returned the same rows (the same
 * list), and the stream showed beside its own saved lines until something else changed.
 */
export function stillHolds(hold: StreamHold, list: unknown, messages: readonly TreeMessage[]): boolean {
  if (hold.list !== list) return false;
  return !messages.some((message) => message.parent_id === hold.parentId && !hold.known.has(message.id));
}

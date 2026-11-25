// SPDX-License-Identifier: AGPL-3.0-or-later
'use client';
import { useCallback, useRef } from 'react';

/**
 * One line of story at a time (the operator, 2026-11-25: "putting an action and a GM message in the same turn put each
 * on a fork of the conversation"): `append` saves a line meant to follow `parent_id` under the newest line this page
 * has written below it, so a GM question sent while the round narrates, and the narration after it, chain instead of
 * both hanging off the action. Edits, interjections and regenerations fork on purpose and use `create` itself.
 */
export function useAppendChain<F extends { parent_id?: string | null }, S extends { id: string }>(
  create: (fields: F) => Promise<S>,
): (fields: F) => Promise<S> {
  const parentOf = useRef(new Map<string, string | null>());
  const tip = useRef<string | null>(null);
  // One save at a time (the operator, 2026-11-25, again: "THE FORK BUG IS STILL FUCKING PRESENT"): an action and a GM
  // message sent together were saved at once, each reading the same newest line before either was written, so both
  // hung off it. Each save now waits for the one before, then reads where the story has got to.
  const queue = useRef<Promise<unknown>>(Promise.resolve());
  return useCallback(
    (fields: F) => {
      const run = queue.current.then(async () => {
        const parent = followOn(fields.parent_id ?? null, tip.current, parentOf.current);
        const saved = await create({ ...fields, parent_id: parent });
        parentOf.current.set(saved.id, parent);
        tip.current = saved.id;
        return saved;
      });
      queue.current = run.catch(() => undefined);
      return run;
    },
    [create],
  );
}

/** Where a line meant to follow `wanted` goes: the newest line written here, when it descends from `wanted`. */
export function followOn(
  wanted: string | null,
  tip: string | null,
  parentOf: ReadonlyMap<string, string | null>,
): string | null {
  if (wanted === null || tip === null) return wanted;
  for (let at: string | null = tip; at !== null; at = parentOf.get(at) ?? null) {
    if (at === wanted) return tip;
    if (!parentOf.has(at)) break;
  }
  return wanted;
}

// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * A chat is a tree: each message names its parent, and a fork is two children of one message.
 * What is shown, and what a model is given, is one branch: the path from the root to a leaf.
 */

export interface TreeMessage {
  id: string;
  parent_id: string | null;
}

/** The messages from the root to `leafId`, oldest first; empty when the leaf is unknown. */
export function branchTo<M extends TreeMessage>(messages: readonly M[], leafId: string): M[] {
  const byId = new Map(messages.map((message) => [message.id, message]));
  const path: M[] = [];
  const seen = new Set<string>();
  let current = byId.get(leafId);
  while (current !== undefined && !seen.has(current.id)) {
    seen.add(current.id);
    path.push(current);
    current = current.parent_id === null ? undefined : byId.get(current.parent_id);
  }
  return path.reverse();
}

/** The children of `parentId` (null: the chat's first messages), in the order given. */
export function childrenOf<M extends TreeMessage>(messages: readonly M[], parentId: string | null): M[] {
  return messages.filter((message) => message.parent_id === parentId);
}

/**
 * The newest leaf under `fromId`: follow the last child at every fork, so a chat opens where it
 * was last written. `messages` must be oldest first.
 */
export function latestLeaf<M extends TreeMessage>(messages: readonly M[], fromId: string | null = null): M | undefined {
  // Each parent's newest child from one pass, then down by a loop: it rescanned every message at every step, by
  // recursion, on renders (run98's Tavern Start: tabs out of memory deep into long chats).
  const newest = new Map<string | null, M>();
  for (const message of messages) newest.set(message.parent_id, message);
  let current: M | undefined = fromId === null ? undefined : messages.find((message) => message.id === fromId);
  const seen = new Set<string>();
  for (let next = newest.get(fromId); next !== undefined && !seen.has(next.id); next = newest.get(next.id)) {
    seen.add(next.id);
    current = next;
  }
  return current;
}

/**
 * Where the person's next line goes: under the newest line below the page's leaf, as the list stands now. A line the
 * page was told is saved (`told`: a server turn's saved frame) that the list doesn't hold yet is the parent all the
 * same, never the line before it (run100's Tavern Start, chat 384aeff4: Ysolde Varrin's line was saved at 00:15:04,
 * the page's list still lacked it at 00:15:54, and Garrow's next line went in beside it, under the narration).
 * `messages` must be oldest first; null for an empty chat.
 */
export function nextParent<M extends TreeMessage>(
  messages: readonly M[],
  shown: string | null,
  told: string | null = null,
): string | null {
  if (told !== null && !messages.some((message) => message.id === told)) return told;
  const from = told ?? shown;
  return from === null ? null : (latestLeaf(messages, from)?.id ?? from);
}

/**
 * The branch last played: from the newest message, wherever it is, down to its latest leaf (the operator,
 * 2026-11-28: "Refreshing the page resets all forks to the latest instead of the most recently active").
 * latestLeaf from the root takes the newest child at each fork, so a fork started later won over the branch
 * where play went on since. Undefined for an empty chat.
 */
export function activeLeaf<M extends TreeMessage & { created_at: string }>(messages: readonly M[]): M | undefined {
  const newest = messages.reduce<M | undefined>(
    (best, message) => (best === undefined || message.created_at > best.created_at ? message : best),
    undefined,
  );
  return newest === undefined ? undefined : (latestLeaf(messages, newest.id) ?? newest);
}

export interface TreeRow<M extends TreeMessage> {
  message: M;
  /** How many forks deep it sits: a single line of turns stays at one depth. */
  depth: number;
  /** Whether it is on the branch shown. */
  onPath: boolean;
  /** Whether nothing follows it (where a branch ends). */
  leaf: boolean;
}

/**
 * The whole tree as rows, depth first in the order given, for a tree view (A8). Depth grows only at
 * a fork, so a straight run of turns reads as one column. `messages` must be oldest first.
 */
export function treeRows<M extends TreeMessage>(messages: readonly M[], pathIds: ReadonlySet<string>): TreeRow<M>[] {
  // Each message once, by id, and walked with a stack, never by recursion (run98's Tavern Start, 2026-12-04: tabs died
  // of a V8 heap out of memory in this walk, "flatMap ← n" over and over, at 2 GB: a line listed twice doubled every
  // subtree under it, and each step copied its path; it ran on every render, the sheet closed or not).
  const children = new Map<string | null, M[]>();
  const listed = new Set<string>();
  for (const message of messages) {
    if (listed.has(message.id)) continue;
    listed.add(message.id);
    const under = children.get(message.parent_id);
    if (under === undefined) children.set(message.parent_id, [message]);
    else under.push(message);
  }
  const rows: TreeRow<M>[] = [];
  const visited = new Set<string>();
  const stack: { message: M; depth: number }[] = [];
  const push = (parentId: string | null, depth: number) => {
    const under = (children.get(parentId) ?? []).filter((message) => !visited.has(message.id));
    const childDepth = under.length > 1 ? depth + 1 : depth;
    for (let at = under.length - 1; at >= 0; at -= 1) {
      const message = under[at];
      if (message !== undefined) stack.push({ message, depth: childDepth });
    }
  };
  push(null, 0);
  for (let next = stack.pop(); next !== undefined; next = stack.pop()) {
    const { message, depth } = next;
    if (visited.has(message.id)) continue;
    visited.add(message.id);
    rows.push({
      message,
      depth,
      onPath: pathIds.has(message.id),
      leaf: (children.get(message.id) ?? []).length === 0,
    });
    push(message.id, depth);
  }
  return rows;
}

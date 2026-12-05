// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it } from 'vitest';
import { activeLeaf, branchTo, treeRows, childrenOf, latestLeaf, nextParent } from './branch';

// a ─ b ─ c
//      └─ d ─ e
const TREE = [
  { id: 'a', parent_id: null },
  { id: 'b', parent_id: 'a' },
  { id: 'c', parent_id: 'b' },
  { id: 'd', parent_id: 'b' },
  { id: 'e', parent_id: 'd' },
];

describe('branch', () => {
  it('walks from the root to a leaf', () => {
    expect(branchTo(TREE, 'c').map((m) => m.id)).toEqual(['a', 'b', 'c']);
    expect(branchTo(TREE, 'e').map((m) => m.id)).toEqual(['a', 'b', 'd', 'e']);
    expect(branchTo(TREE, 'missing')).toEqual([]);
  });

  it('stops on a cycle instead of looping', () => {
    const cycle = [
      { id: 'x', parent_id: 'y' },
      { id: 'y', parent_id: 'x' },
    ];
    expect(branchTo(cycle, 'x').map((m) => m.id)).toEqual(['y', 'x']);
  });

  it('lists a fork and opens on the newest leaf', () => {
    expect(childrenOf(TREE, 'b').map((m) => m.id)).toEqual(['c', 'd']);
    expect(latestLeaf(TREE)?.id).toBe('e');
    expect(latestLeaf(TREE, 'c')?.id).toBe('c');
    expect(latestLeaf([])).toBeUndefined();
  });
});

describe('treeRows', () => {
  it('lists the tree depth first, deeper only at forks, marking the shown branch and its ends', () => {
    const messages = [
      { id: 'a', parent_id: null },
      { id: 'b', parent_id: 'a' },
      { id: 'c1', parent_id: 'b' },
      { id: 'c2', parent_id: 'b' },
      { id: 'd', parent_id: 'c2' },
    ];
    expect(
      treeRows(messages, new Set(['a', 'b', 'c2', 'd'])).map((row) => [row.message.id, row.depth, row.onPath, row.leaf]),
    ).toEqual([
      ['a', 0, true, false],
      ['b', 0, true, false],
      ['c1', 1, false, true],
      ['c2', 1, true, false],
      ['d', 1, true, true],
    ]);
  });
});

describe('activeLeaf', () => {
  // The operator, 2026-11-28: "Refreshing the page resets all forks to the latest instead of the most recently active".
  const at = (id: string, parent: string | null, created: string) => ({ id, parent_id: parent, created_at: created });
  it('opens the branch where play went on last, not the fork started last', () => {
    // a → b (old branch, played on: b → d at 10:05), a → c (a fork made at 10:02, left since).
    const messages = [at('a', null, '10:00'), at('b', 'a', '10:01'), at('c', 'a', '10:02'), at('d', 'b', '10:05')];
    expect(latestLeaf(messages)?.id).toBe('c');
    expect(activeLeaf(messages)?.id).toBe('d');
  });
  it('follows the newest line to the leaf below it, and is undefined for no messages', () => {
    const messages = [at('a', null, '10:00'), at('b', 'a', '10:03'), at('c', 'b', '10:01')];
    expect(activeLeaf(messages)?.id).toBe('c');
    expect(activeLeaf([])).toBeUndefined();
  });
});

describe('treeRows at scale', () => {
  it('lists a line given twice once, and walks a long chat without recursion', () => {
    // run98's Tavern Start: a line listed twice doubled every subtree under it, and the tab died at 2 GB.
    const chain = Array.from({ length: 5000 }, (_, at) => ({ id: `m${at}`, parent_id: at === 0 ? null : `m${at - 1}` }));
    const doubled = [...chain.slice(0, 10), ...chain.slice(0, 10), ...chain.slice(10)];
    const rows = treeRows(doubled, new Set(['m4999']));
    expect(rows).toHaveLength(5000);
    expect(new Set(rows.map((row) => row.message.id)).size).toBe(5000);
    expect(rows.at(-1)).toMatchObject({ depth: 0, onPath: true, leaf: true });
  });

  describe("the next line's parent (run100's Tavern Start, chat 384aeff4)", () => {
    // narration ─ Ysolde's line (saved by a server turn): the page shows the narration until its list has her line.
    const narration = { id: 'narration', parent_id: 'seat' };
    const ysolde = { id: 'ysolde', parent_id: 'narration' };
    const before = [{ id: 'seat', parent_id: null }, narration];

    it('goes under a line the server saved once the list has it', () => {
      expect(nextParent([...before, ysolde], 'narration', 'ysolde')).toBe('ysolde');
      // The page's leaf not yet moved to it: the newest line below is followed all the same.
      expect(nextParent([...before, ysolde], 'narration')).toBe('ysolde');
    });

    it('goes under a line the server saved before the list has it, never beside it', () => {
      expect(nextParent(before, 'narration', 'ysolde')).toBe('ysolde');
    });

    it('follows a line saved under the told one since', () => {
      const event = { id: 'event', parent_id: 'ysolde' };
      expect(nextParent([...before, ysolde, event], 'narration', 'ysolde')).toBe('event');
    });

    it('is the shown leaf with nothing newer, and null in an empty chat', () => {
      expect(nextParent(before, 'narration')).toBe('narration');
      expect(nextParent([], null)).toBeNull();
    });
  });
});

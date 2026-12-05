// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it } from 'vitest';
import { stillHolds } from './streamHold';

const before = [
  { id: 'a', parent_id: null },
  { id: 'b', parent_id: 'a' },
];

describe('stillHolds', () => {
  it('holds the stream while the list has not caught up', () => {
    const list = before;
    expect(stillHolds({ list, parentId: 'b', known: new Set(['a', 'b']) }, list, before)).toBe(true);
  });

  it('lets go once the list is read again', () => {
    expect(stillHolds({ list: before, parentId: 'b', known: new Set(['a', 'b']) }, [...before], before)).toBe(false);
  });

  it('lets go when the list it was held against already lists the saved reply (no doubles)', () => {
    const list = [...before, { id: 'c', parent_id: 'b' }];
    expect(stillHolds({ list, parentId: 'b', known: new Set(['a', 'b']) }, list, list)).toBe(false);
  });

  it('a line under the parent from before the reply (an older swipe or fork) is not the reply', () => {
    const list = [...before, { id: 'old', parent_id: 'b' }];
    expect(stillHolds({ list, parentId: 'b', known: new Set(['a', 'b', 'old']) }, list, list)).toBe(true);
  });

  it('a first line has no parent', () => {
    const list = [{ id: 'first', parent_id: null }];
    expect(stillHolds({ list, parentId: null, known: new Set() }, list, list)).toBe(false);
  });
});

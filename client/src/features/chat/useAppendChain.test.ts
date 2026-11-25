// SPDX-License-Identifier: AGPL-3.0-or-later
import { act, renderHook } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { followOn, useAppendChain } from './useAppendChain';

describe('followOn', () => {
  it('follows the newest line written below the one asked for', () => {
    const parentOf = new Map<string, string | null>([
      ['gm_q', 'action'],
      ['gm_a', 'gm_q'],
    ]);
    expect(followOn('action', 'gm_a', parentOf)).toBe('gm_a');
  });

  it('keeps the parent asked for when the newest line is elsewhere, or nothing was written', () => {
    expect(followOn('action', 'other', new Map([['other', 'elsewhere']]))).toBe('action');
    expect(followOn('action', null, new Map())).toBe('action');
    expect(followOn(null, 'gm_a', new Map())).toBeNull();
  });
});

describe('useAppendChain', () => {
  it('chains an action, a GM question sent during the round, and the narration after it (the fork, 2026-11-25)', async () => {
    let next = 0;
    const made: { id: string; parent_id: string | null }[] = [];
    const create = async (fields: { parent_id?: string | null }) => {
      const one = { id: `m${(next += 1)}`, parent_id: fields.parent_id ?? null };
      made.push(one);
      return one;
    };
    const { result } = renderHook(() => useAppendChain(create));
    await act(async () => {
      const action = await result.current({ parent_id: 'leaf' });
      // The GM question goes in while the round runs, still against the action as the page's leaf.
      await result.current({ parent_id: action.id });
      // The round's narration, meant for the action, follows the question instead of forking beside it.
      await result.current({ parent_id: action.id });
    });
    expect(made.map((one) => one.parent_id)).toEqual(['leaf', 'm1', 'm2']);
  });

  it('chains an action and a GM message sent at the same moment (the fork, again, 2026-11-25 06:48:10Z)', async () => {
    let next = 0;
    const made: { id: string; parent_id: string | null }[] = [];
    // A slow server: each save answers later, so two sent together overlap as they did in play.
    const create = async (fields: { parent_id?: string | null }) => {
      await new Promise((resolve) => setTimeout(resolve, 20));
      const one = { id: `m${(next += 1)}`, parent_id: fields.parent_id ?? null };
      made.push(one);
      return one;
    };
    const { result } = renderHook(() => useAppendChain(create));
    await act(async () => {
      const first = await result.current({ parent_id: 'leaf' });
      // Both against the same leaf, sent together without waiting: the action and the GM question.
      await Promise.all([result.current({ parent_id: first.id }), result.current({ parent_id: first.id })]);
    });
    expect(made.map((one) => one.parent_id)).toEqual(['leaf', 'm1', 'm2']);
  });
});

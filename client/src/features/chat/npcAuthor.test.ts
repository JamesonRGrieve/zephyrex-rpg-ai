// @vitest-environment node
// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it } from 'vitest';
import cases from '../../../../contract/npc-author-cases.json';
import { npcFigures } from './npcAuthor';

describe('the npc author cases both twins run', () => {
  it.each(cases.cases)('$name', ({ line, figures }) => {
    expect(npcFigures(line, cases.people)).toEqual(figures);
  });
});

// The operator, 2026-11-25: "it's authoring an NPC for... The bar. Not the barkeep." Twin of NpcAuthor_test.
describe('npcFigures and things', () => {
  it('meets no one in a thing approached, and the barkeep still', () => {
    const people = [{ id: 'f', name: 'Fennick Quill' }];
    expect(npcFigures('Fennick Quill walks up to the bar and orders an ale.', people)).toEqual([]);
    expect(npcFigures('Fennick Quill walks up to the barkeep.', people).map((one) => one.role)).toEqual(['barkeep']);
  });
});

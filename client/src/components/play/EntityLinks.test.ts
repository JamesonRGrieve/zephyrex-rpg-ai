// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it } from 'vitest';
import { linkableEntities } from './EntityLinks';

// The operator, 2026-11-25: "If they're a character they should be tagged and act as one, if we don't know their
// name. Their character page should still work."
describe('linkableEntities', () => {
  const rows = [
    { id: 'bastian', name: 'Lord Bastian Ashgrove', kind: 'person' },
    { id: 'seraphine', name: 'Seraphine Dusk', kind: 'person' },
    { id: 'manor', name: 'Ashgrove Manor', kind: 'location' },
    { id: 'note', name: 'A note', kind: 'journal' },
  ];
  const naming = [
    { id: 'bastian', name: 'Lord Bastian Ashgrove', unnamed_as: 'a human heir', known: false },
    { id: 'seraphine', name: 'Seraphine Dusk', unnamed_as: 'a human cleric', known: true },
  ];

  it('links someone known only by sight by their tag, as written and opening a sentence, never by their name', () => {
    const links = linkableEntities(rows, naming);
    expect(links.filter((one) => one.id === 'bastian')).toEqual([
      { id: 'bastian', name: 'a human heir', kind: 'person', shownAs: 'a human heir' },
      { id: 'bastian', name: 'A human heir', kind: 'person', shownAs: 'a human heir' },
    ]);
  });

  it('links everyone else by name, and records that are not people, places or items not at all', () => {
    const links = linkableEntities(rows, naming);
    expect(links.find((one) => one.id === 'seraphine')).toEqual({ id: 'seraphine', name: 'Seraphine Dusk', kind: 'person' });
    expect(links.find((one) => one.id === 'manor')).toEqual({ id: 'manor', name: 'Ashgrove Manor', kind: 'location' });
    expect(links.some((one) => one.id === 'note')).toBe(false);
  });
});

// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it } from 'vitest';
import { inventoryLine, mapChoices, takenLine } from './seatActions';

// The operator, 2026-11-26: "Right click interact in the vtt should trigger action lines in the chat as if typed".
describe('seatActions', () => {
  it('offers talk, examine and attack on another person, and nothing on the seat itself', () => {
    const choices = mapChoices({ kind: 'token', name: 'Brakka', personId: 'p-brakka' }, 'p-fennick');
    expect(choices.map((one) => one.label)).toEqual(['Talk to Brakka', 'Examine Brakka', 'Attack Brakka']);
    expect(choices[0]?.line).toBe('turns to Brakka to talk.');
    expect(mapChoices({ kind: 'token', name: 'Fennick', personId: 'p-fennick' }, 'p-fennick')).toEqual([]);
  });

  it('picks up and examines an item lying on the map, the pick-up taking it first', () => {
    const [pick, look] = mapChoices({ kind: 'item', id: 'i1', name: 'silver key' }, 'p-fennick');
    expect(pick).toEqual({ label: 'Pick up silver key', line: 'picks up the silver key.', pickUp: true });
    expect(look?.line).toBe('examines the silver key.');
  });

  it('examines or uses a feature; a bare square and a seatless GM get nothing of the chat', () => {
    expect(mapChoices({ kind: 'feature', name: 'hearth' }, 'p-fennick').map((one) => one.line)).toEqual([
      'examines the hearth.',
      'uses the hearth.',
    ]);
    expect(mapChoices({ kind: 'square' }, 'p-fennick')).toEqual([]);
    expect(mapChoices({ kind: 'item', name: 'key' }, null)).toEqual([]);
  });

  it('says what the panel did: taking, dropping, giving and using', () => {
    expect(takenLine({ name: 'torch' })).toBe('picks up the torch.');
    expect(takenLine({ name: 'arrows', quantity: 20 })).toBe('picks up 20 arrows.');
    expect(inventoryLine({ kind: 'drop', item: { name: 'torch' } })).toBe('drops the torch.');
    expect(inventoryLine({ kind: 'give', item: { name: 'rope' }, to: { name: 'Brakka' } })).toBe(
      'hands Brakka the rope.',
    );
    expect(inventoryLine({ kind: 'use', item: { name: 'potion of healing' } })).toBe('uses the potion of healing.');
  });
});

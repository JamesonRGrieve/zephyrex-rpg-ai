// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it } from 'vitest';
import { aiTurn, combatLine, fightRefusal, readEncounter, unresolvedLine, waitingLine } from './combat';

const RAW = {
  id: 'e1',
  status: 'running',
  round: 2,
  current_combatant_id: 'c2',
  combatants: [
    { id: 'c1', name: 'Tam Quickfoot', person_id: 'tam', is_defeated: false },
    { id: 'c2', name: 'Drowned Thing', person_id: 'thing', is_defeated: false },
  ],
};

describe('combat', () => {
  it('reads whose turn it is, and an AI turn is anyone standing who is not the seat', () => {
    const encounter = readEncounter(RAW);
    expect(encounter?.running).toBe(true);
    const notTam = (id: string) => id !== 'tam';
    expect(aiTurn(encounter!, notTam)?.name).toBe('Drowned Thing');
    expect(aiTurn({ ...encounter!, currentId: 'c1' }, notTam)).toBeNull();
  });

  it("states the VTT's result, never inventing one", () => {
    expect(combatLine('Drowned Thing', ['Tam Quickfoot'], { hit: true, roll: 17, damage: 5, target_hp: 3 })).toBe(
      'Drowned Thing attacks Tam Quickfoot (rolled 17): hit, 5 damage; 3 HP left.',
    );
    expect(combatLine('Drowned Thing', ['Tam Quickfoot'], { hit: false, roll: 4 })).toBe(
      'Drowned Thing attacks Tam Quickfoot (rolled 4): miss.',
    );
    expect(combatLine('Drowned Thing', [], null)).toBe('Drowned Thing holds.');
  });

  it('says a turn the VTT resolved nothing for struck no blow', () => {
    expect(unresolvedLine('Wren Ashfield')).toBe(
      "Wren Ashfield's attempt matches nothing the VTT can resolve in this fight: no blow is struck.",
    );
  });

  it("says a waiting line's move hasn't happened yet", () => {
    expect(waitingLine('Fennick Quill')).toBe("Fennick Quill's move waits for their own turn: it has not happened yet.");
  });
});

describe('fightRefusal', () => {
  it("is the VTT's reason when a called fight didn't start, and nothing otherwise", () => {
    expect(fightRefusal({ started: false, reason: "the VTT couldn't start the fight: Roll or set initiative first" })).toBe(
      "the VTT couldn't start the fight: Roll or set initiative first",
    );
    // The operator's narrative chat, 2026-12-04: "narrative play" was shown as a fight that couldn't start.
    for (const reason of [
      'no fight',
      'already',
      'over',
      'no decision',
      '',
      'narrative play',
      'no foe on the scene',
      'not sure enough of a fight',
      'no one on the scene',
    ])
      expect(fightRefusal({ started: false, reason })).toBeNull();
    expect(fightRefusal({ started: true, reason: '' })).toBeNull();
    expect(fightRefusal(null)).toBeNull();
  });
});

describe('combatLine for a save spell', () => {
  it("tells the target's save against the DC, never a hit or miss", () => {
    // The VTT's cantrips (bc54aa7): a save spell's roll is the target's save.
    const line = combatLine('Corin Ashvale', ['Brannoc Two-Fists'], {
      save_ability: 'dexterity',
      save_dc: 13,
      saved: false,
      roll: 7,
      total: 9,
      damage: 6,
      target_hp: 26,
    });
    expect(line).toBe(
      'Corin Ashvale casts at Brannoc Two-Fists: Dexterity save against DC 13, rolled 9: failed, 6 damage; 26 HP left.',
    );
  });
});

describe('combatLine for a healing spell', () => {
  it('tells what it restored, never a hit or a miss', () => {
    // The VTT's levelled spells (12e8acb): a heal's result carries healed.
    expect(combatLine('Sister Maelis Varn', ['Brakka Ironmantle'], { healed: 7, target_hp: 19, slot_level: 1 })).toBe(
      'Sister Maelis Varn heals Brakka Ironmantle: 7 HP restored; 19 HP now.',
    );
  });
});

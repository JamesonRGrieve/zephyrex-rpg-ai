// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it } from 'vitest';
import {
  aiTurn,
  asksCheck,
  attackStakesLine,
  combatLine,
  fightRefusal,
  gmRuns,
  readEncounter,
  strikeOptions,
  unresolvedLine,
  waitingLine,
} from './combat';
import { statedOutcomes } from './rollStakes';
import { rollEcho } from './voiceGuard';

describe("an attack's outcomes before its roll (the operator, 2026-12-13)", () => {
  const stakes = {
    action: 'Longsword',
    save_dc: null,
    on_miss: 'No damage',
    hit_at: 'AC 16: a total of 16 or more hits (+5 to hit: a d20 of 11 or more)',
    on_hit: '1d8+3 slashing damage',
    on_crit: 'A natural 20 hits whatever the total, and the damage dice roll 2 times: 2d8+3 slashing damage',
    on_fumble: null,
  };

  it('says whom, with what, and each outcome the VTT stated, and reads back in the details', () => {
    const line = attackStakesLine('Brann', 'the Guard', stakes);
    expect(line).toBe(
      'Brann attacks the Guard with Longsword. To hit: AC 16: a total of 16 or more hits (+5 to hit: a d20 of 11 or' +
        ' more). Hit: 1d8+3 slashing damage. Miss: No damage. Critical: A natural 20 hits whatever the total, and the' +
        ' damage dice roll 2 times: 2d8+3 slashing damage.',
    );
    expect(statedOutcomes(line)?.outcomes.map((one) => one.when)).toEqual(['To hit', 'Hit', 'Miss', 'Critical']);
    expect(rollEcho(line)).toBe(true);
  });

  it("a save spell's are the target's saving throw", () => {
    const line = attackStakesLine('Maelis', 'the Guard', {
      action: 'Sacred Flame',
      save_dc: 12,
      hit_at: 'DC 12 Dexterity saving throw: the target saves on a total of 12 or more (+1: a d20 of 11 or more)',
      on_hit: 'On a failed save: 1d8 radiant damage',
      on_miss: 'On a successful save: no damage',
      on_crit: null,
      on_fumble: null,
    });
    expect(line.startsWith('Maelis casts Sacred Flame at the Guard. To save: DC 12')).toBe(true);
    expect(statedOutcomes(line)?.outcomes.map((one) => one.when)).toEqual(['To save', 'Failed save', 'Saved']);
    expect(rollEcho(line)).toBe(true);
  });

  it('a grapple or shove is used on someone, never cast (scen203)', () => {
    const line = attackStakesLine(
      'Fennick Quill',
      "the half-orc's two mates",
      {
        action: 'Shove (knock prone)',
        save_dc: 11,
        hit_at: "DC 11 Strength saving throw, the target's better of Strength or Dexterity: it saves on a total of 11",
        on_hit: 'On a failed save: the target has the Prone condition',
        on_miss: 'On a successful save: nothing happens',
        on_crit: null,
        on_fumble: null,
      },
      'unarmed',
    );
    expect(line.startsWith("Fennick Quill uses Shove (knock prone) on the half-orc's two mates. To save: DC 11")).toBe(
      true,
    );
    expect(statedOutcomes(line)?.outcomes.map((one) => one.when)).toEqual(['To save', 'Failed save', 'Saved']);
  });
});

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

  it('tells a move toward the target before the blow, or the dash that falls short', () => {
    const dashed = { name: 'Dash', hit: false, damage: 0, roll: 0, moved: { feet: 60, dashed: true, reached: false } };
    expect(combatLine('Fennick Quill', ['The Quay Watchman'], dashed)).toBe(
      'Fennick Quill dashes 60 ft toward The Quay Watchman, not yet in reach: no blow is struck.',
    );
    const closed = { hit: true, roll: 15, damage: 5, target_hp: 6, moved: { feet: 20, dashed: false, reached: true } };
    expect(combatLine('Fennick Quill', ['The Quay Watchman'], closed)).toBe(
      'Fennick Quill closes 20 ft. Fennick Quill attacks The Quay Watchman (rolled 15): hit, 5 damage; 6 HP left.',
    );
  });

  it('says a turn the VTT resolved nothing for struck no blow', () => {
    expect(unresolvedLine('Wren Ashfield')).toBe(
      "Wren Ashfield's attempt matches nothing the VTT can resolve in this fight: no blow is struck.",
    );
    expect(unresolvedLine('Fennick Quill', 'The Quay Watchman, with the Shortsword')).toBe(
      "Fennick Quill can't reach The Quay Watchman with the Shortsword: no blow is struck.",
    );
  });

  it("says a waiting line's move hasn't happened yet", () => {
    expect(waitingLine('Fennick Quill')).toBe('Fennick Quill has not acted yet this round.');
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

// run105e's gm-hooks, 2026-12-08: nine bystanders each took one GM line, and ten lines moved the river-men brawl
// one round.
describe('gmRuns', () => {
  const fight = readEncounter({
    id: 'e2',
    status: 'running',
    round: 2,
    current_combatant_id: 'c1',
    combatants: [
      { id: 'c1', name: 'Fennick Quill', person_id: 'fennick', is_defeated: false, disposition: 'friendly' },
      { id: 'c2', name: "Ysolde's Rivermen", person_id: 'rivermen', is_defeated: false, disposition: 'hostile' },
      { id: 'c3', name: 'The Quay Watchman', person_id: 'watchman', is_defeated: false, disposition: 'neutral' },
      { id: 'c4', name: 'A hired sword', person_id: 'sword', is_defeated: false, disposition: 'friendly' },
      { id: 'c5', name: 'Someone unsaid', person_id: 'unsaid', is_defeated: false },
    ],
  })!;
  const party = new Set(['fennick']);
  const of = (id: string) => fight.combatants.find((one) => one.personId === id);

  it("reads each combatant's stance", () => {
    expect(of('watchman')?.disposition).toBe('neutral');
    expect(of('unsaid')?.disposition).toBeNull();
  });

  it('gives the GM the NPCs on a side, and the AI the party and the bystanders', () => {
    expect(gmRuns(of('rivermen'), party)).toBe(true);
    expect(gmRuns(of('sword'), party)).toBe(true);
    expect(gmRuns(of('unsaid'), party)).toBe(true);
    expect(gmRuns(of('watchman'), party)).toBe(false);
    expect(gmRuns(of('fennick'), party)).toBe(false);
    expect(gmRuns(undefined, party)).toBe(false);
  });
});

describe('combatLine for a spell that never misses', () => {
  it('says what it dealt, with no roll and no hit or miss', () => {
    expect(
      combatLine('Wren Ashfield', ['The ghoul'], {
        hit: true,
        roll: 0,
        total: 0,
        natural_roll: null,
        saved: null,
        save_dc: null,
        damage: 9,
        damage_roll: 9,
        slot_level: 1,
        target_hp: 3,
      }),
    ).toBe('Wren Ashfield casts at The ghoul: 9 damage; 3 HP left.');
  });

  it('names the spell when the turn says which (scen200: Magic Missile told as crimson flame)', () => {
    const missile = { hit: true, roll: 0, natural_roll: null, damage: 9, slot_level: 1, target_hp: 23 };
    expect(combatLine('Corin Ashvale', ['Brannoc Two-Fists'], missile, 'Magic Missile')).toBe(
      'Corin Ashvale casts Magic Missile at Brannoc Two-Fists: 9 damage; 23 HP left.',
    );
  });

  it("tells a grapple or shove as the target's save and what it did, never a spell cast (Zephyrex VTT 43b6e05)", () => {
    const failed = {
      saved: false,
      save_dc: 12,
      save_ability: 'strength',
      roll: 5,
      total: 7,
      hit: true,
      damage: 0,
      condition: 'Prone',
    };
    expect(combatLine('Fennick Quill', ["the half-orc's two mates"], failed, 'Shove (knock prone)', 'unarmed')).toBe(
      "Fennick Quill uses Shove (knock prone) on the half-orc's two mates: Strength save against DC 12, rolled 7: failed; the half-orc's two mates now prone.",
    );
    const pushed = {
      saved: false,
      save_dc: 12,
      save_ability: 'dexterity',
      roll: 3,
      total: 4,
      hit: true,
      damage: 0,
      pushed_to: [4, 5],
    };
    expect(combatLine('Brakka Ironmantle', ['the half-orc dockhand'], pushed, 'Shove (push 5 ft)', 'unarmed')).toBe(
      'Brakka Ironmantle uses Shove (push 5 ft) on the half-orc dockhand: Dexterity save against DC 12, rolled 4: failed; the half-orc dockhand pushed back 5 ft.',
    );
    const saved = { saved: true, save_dc: 13, save_ability: 'strength', roll: 14, total: 16, hit: false, damage: 0 };
    expect(combatLine('Brakka Ironmantle', ['the half-orc dockhand'], saved, 'Grapple', 'unarmed')).toBe(
      'Brakka Ironmantle uses Grapple on the half-orc dockhand: Strength save against DC 13, rolled 16: saved; nothing happens.',
    );
  });
});

describe('combatLine for a levelled attack spell', () => {
  it('still says the roll, hit or miss', () => {
    expect(
      combatLine('Wren Ashfield', ['The ghoul'], {
        hit: true,
        roll: 17,
        natural_roll: 12,
        slot_level: 1,
        damage: 14,
        target_hp: 0,
      }),
    ).toBe('Wren Ashfield attacks The ghoul (rolled 17): hit, 14 damage; 0 HP left.');
  });
});

describe('combatLine for a Multiattack', () => {
  it('says each strike, how many hit and the whole damage', () => {
    const strikes = [
      { name: 'Slam', hit: true, roll: 15, damage: 6 },
      { name: 'Slam', hit: false, roll: 7, damage: 0 },
    ];
    expect(
      combatLine('The animated armour', ['Fennick Quill'], { hit: true, roll: 15, damage: 6, target_hp: 21, strikes }),
    ).toBe('The animated armour attacks Fennick Quill twice (rolled 15, 7): 1 hit, 6 damage; 21 HP left.');
  });

  it('says when every strike misses, and reads one strike as a plain attack', () => {
    const missed = [
      { name: 'Slam', hit: false, roll: 4 },
      { name: 'Slam', hit: false, roll: 9 },
      { name: 'Claw', hit: false, roll: 2 },
    ];
    expect(combatLine('The ogre', ['Wren'], { hit: false, roll: 4, damage: 0, strikes: missed })).toBe(
      'The ogre attacks Wren three times (rolled 4, 9, 2): all miss.',
    );
    expect(
      combatLine('The ogre', ['Wren'], { hit: true, roll: 18, damage: 9, target_hp: 3, strikes: [{ hit: true, roll: 18 }] }),
    ).toBe('The ogre attacks Wren (rolled 18): hit, 9 damage; 3 HP left.');
  });
});

describe('a fight turn the VTT resolves nothing for', () => {
  it('is a skill check when the line names no fight action and the page can roll one', () => {
    // scen198's fennick: a palmed ring mid-brawl, "matches nothing the VTT can resolve", and no roll.
    expect(asksCheck({ reason: 'the line describes no action' }, true)).toBe(true);
    expect(asksCheck({ reason: 'the line describes no action' }, false)).toBe(false);
    // A calm line the roll gate asks a check of (scen201: Persuasion and Insight mid-brawl, told with no roll).
    expect(asksCheck({ reason: 'no attack' }, true)).toBe(true);
    expect(asksCheck({ reason: 'which target' }, true)).toBe(false);
    expect(asksCheck(null, true)).toBe(false);
  });
});

describe('the strike question', () => {
  it('offers the targets as the party knows them', () => {
    const cast = [
      { name: 'Brannoc Two-Fists', unnamed_as: 'the half-orc dockhand', known: false },
      { name: 'Mags Thornbury', unnamed_as: 'the barrel-armed landlady', known: true },
    ];
    expect(strikeOptions(['Brannoc Two-Fists', 'Mags Thornbury'], cast)).toEqual([
      'The half-orc dockhand',
      'Mags Thornbury',
    ]);
  });
});

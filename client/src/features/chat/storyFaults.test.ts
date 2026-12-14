// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it } from 'vitest';
import { type SavedLine, descriptorOf, storyFaults } from './storyFaults';

const CAST = ['Inspector Mira Kettle', 'Delphine Halloway', 'Quentin Ashford', 'Bram Holloway', 'Tamsin Reed'];
const line = (id: string, role: string, speaker: string | null, text: string): SavedLine => ({ id, role, speaker, text });
const faultsOf = (lines: SavedLine[], earlier: string[] = []) =>
  storyFaults(lines, 'Quentin Ashford', CAST, earlier).map((one) => `${one.id}: ${one.fault}`);

// Every line here is one the operator's Missing Merchant chat saved on 2026-12-11.
describe('storyFaults', () => {
  it('finds the barkeep speaking in the narrator’s line', () => {
    const said =
      'The barkeep looks up as you enter, a weathered woman with silver-streaked hair. "Evening. What\'ll it be?"';
    expect(faultsOf([line('a', 'narrator', null, said)])).toEqual(['a: speech in the narration']);
  });

  it('finds someone glancing at themselves', () => {
    const said = "Inspector Mira Kettle's eyes flick to Inspector Mira Kettle, a silent plea for intervention.";
    expect(faultsOf([line('a', 'character', 'Inspector Mira Kettle', said)])).toEqual(['a: someone acts on themselves']);
  });

  it('finds a word of emphasis saved as an action', () => {
    const said =
      'Inspector Mira Kettle (to Quentin Ashford): "Bad cop doesn\'t mean"\nInspector Mira Kettle useless\nInspector Mira Kettle (to Quentin Ashford): "cop."';
    expect(faultsOf([line('a', 'character', 'Inspector Mira Kettle', said)])).toEqual(['a: a stray word as a line']);
  });

  it('finds a refusal in a character’s mouth', () => {
    const said =
      'Delphine Halloway (to everyone): "I\'m cutting this scene short as it\'s derailing the roleplay and becoming inappropriate."';
    expect(faultsOf([line('a', 'character', 'Delphine Halloway', said)])).toEqual(['a: out of the story']);
  });

  it('finds a line said again word for word', () => {
    const said = 'The fog swallows the sound of the front door closing.';
    expect(faultsOf([line('a', 'narrator', null, said)], [said])).toEqual(['a: a line said again']);
  });

  it('leaves a scene banner shown again on a return to the scene (scen189, 2026-12-12)', () => {
    const banner = '[location: The Leaning Lantern | Harrowgate]';
    expect(faultsOf([line('a', 'narrator', null, banner)], [banner])).toEqual([]);
  });

  it('leaves the VTT’s own roll lines out', () => {
    expect(faultsOf([{ ...line('a', 'narrator', 'Tobin Reddle', 'Tobin Reddle holds.'), channel: 'roll' }])).toEqual([]);
  });

  it('leaves the seat’s own line, said again, to the player', () => {
    const said = 'Quentin Ashford attacks the watchman with his shortsword';
    expect(faultsOf([line('a', 'character', 'Quentin Ashford', said)], [said])).toEqual([]);
  });

  it('finds the narrator walking the seat out of the scene', () => {
    const said = 'The fog swallows the Halloway house as you descend the front steps.';
    expect(faultsOf([line('a', 'narrator', null, said)])).toEqual(['a: the narrator acts for the seat']);
  });

  it('finds Mira’s action saved under Delphine', () => {
    const said = 'Inspector Mira Kettle steps between Quentin and Delphine, hands raised in a placating gesture.';
    expect(faultsOf([line('a', 'character', 'Delphine Halloway', said)])).toEqual(['a: a line under the wrong name']);
  });

  it('passes the story’s good lines', () => {
    expect(
      faultsOf([
        line('a', 'narrator', null, 'The parlour door closes softly behind you.'),
        line('b', 'character', 'Delphine Halloway', 'Delphine Halloway (to everyone): "GET OFF MY PROPERTY."'),
        line('c', 'character', 'Bram Holloway', 'Bram Holloway (to Inspector Mira Kettle): "Is this... normal for bards?"'),
        line('d', 'user', 'Quentin Ashford', 'Quentin Ashford (to everyone): "They\'ll have water."'),
      ]),
    ).toEqual([]);
  });
  it("leaves a label in quotes out of the narration's speech", () => {
    const ledger =
      'The ledger details seizures. All marked "unpaid debts" or "smuggling suspicion" or "illegal goods." Delia\'s name appears.';
    const lines = [
      { id: 'a', role: 'narrator', speaker: null, text: ledger },
      { id: 'b', role: 'narrator', speaker: null, text: 'The half-orc blinks. "You... what?"' },
    ];
    expect(storyFaults(lines, 'Fennick Quill', []).map((one) => [one.id, one.fault])).toEqual([
      ['b', 'speech in the narration'],
    ]);
  });
  it('takes one verb as an action, never a copied hold or a name scrap', () => {
    const cast = ['Saffi Lark', 'The Quay Watchman', 'Brakka Ironmantle'];
    const lines = [
      { id: 'a', role: 'character', speaker: 'Saffi Lark', text: 'Saffi Lark giggles.' },
      { id: 'b', role: 'character', speaker: 'The Quay Watchman', text: 'The Quay Watchman holds.' },
      { id: 'c', role: 'character', speaker: 'Brakka Ironmantle', text: 'Brakka Ironmantle Ironmantle.' },
    ];
    expect(storyFaults(lines, 'Fennick Quill', cast).map((one) => one.id)).toEqual(['b', 'c']);
  });
  it('takes words read from a paper as no one speaking', () => {
    const will =
      'A paper inside the box is folded into thirds. "I bequeath to my daughter Ysolde Varrin all my goods, lands, and the heron seal..." The second part is a letter.';
    const lines = [{ id: 'a', role: 'narrator', speaker: null, text: will }];
    expect(storyFaults(lines, 'Fennick Quill', [])).toEqual([]);
  });
});

// Every line here is one scen203 saved (The Tavern Start, 2026-12-14, dev e448436): each pins a fault the transcript
// audit found, so the suite fails on it without anyone reading the transcript.
describe('storyFaults on scen203', () => {
  const SEAT = 'Fennick Quill';
  const TAVERN = [
    'Fennick Quill',
    'Brakka Ironmantle',
    'Brannoc Two-Fists',
    "Brannoc's Mates",
    'Delia Marsh',
    'Ysolde Varrin',
  ];
  const kinds = (lines: SavedLine[], earlier: string[] = [], descriptions: Record<string, string> = {}) =>
    storyFaults(lines, SEAT, TAVERN, earlier, descriptions).map((one) => one.fault);

  it.each([
    [
      '317b4305',
      "Rain hammers the cobblestones as you make the wet walk down to the quay. The Customs House squats at the water's edge.",
    ],
    [
      '1424b33b',
      "The half-orc's mate twists aside as Fennick Quill lunges, the halfling's shoulder missing his ribs by inches.",
    ],
    [
      '5709c873',
      "The pick slips in the mechanism with a soft click, but the lock doesn't turn. You work at it again, feeling the pins resist your efforts.",
    ],
    [
      '27fc7202',
      "The alley is dark and empty. You make good time back to the Lantern's cellar door. You knock twice, the signal Ysolde gave you.",
    ],
    ['01afb31b', "The small lock resists your tools stubbornly. You work at it for another minute, but it won't budge."],
    ['c7f049e9', 'The cellar door groans as you slide the bolt back. Cold morning air seeps in.'],
  ])("finds the narrator telling the seat's act (%s)", (id, text) => {
    expect(kinds([line(id, 'narrator', null, text)])).toContain('the narrator acts for the seat');
  });

  it("finds the mate's lunge told again for Brannoc's own miss (465a3fd1)", () => {
    const lunge = "The half-orc dockhand's mate on the left lunges forward with a wild punch aimed at Brakka's midsection.";
    expect(kinds([line('465a3fd1', 'narrator', null, lunge)], [lunge])).toContain('a line said again');
  });

  it("finds a roll and its outcomes in Delia's mouth and in the narration (c5f7182a, 49f7b7e9)", () => {
    const delia =
      'Delia Marsh (to everyone): "[Roll] Fennick Quill tries to remember if he saw anyone enter or leave through the' +
      ' Lantern\'s cellar door while he was losing at bones: Recall (medium), DC 13."';
    expect(kinds([line('c5f7182a', 'character', 'Delia Marsh', delia)])).toContain("the table's lines in the story");
    const told = '[Roll] Fennick Quill: Insight (medium). Rolled 3 against 15: fails.';
    expect(kinds([line('n', 'narrator', null, told)])).toContain("the table's lines in the story");
    expect(kinds([line('ok', 'narrator', null, 'The lock holds fast. Somewhere above, a board creaks.')])).toEqual([]);
  });

  it('finds the table GM guessing the hours to dawn, and passes an answer that says the story has not told (a38c4d32)', () => {
    const guessed =
      "The story hasn't told how long until dawn.\n\nI'd estimate at least 4-5 hours until dawn based on typical tavern hours.";
    const gm = (id: string, text: string): SavedLine => ({ id, role: 'narrator', speaker: null, text, channel: 'gm' });
    expect(kinds([gm('a38c4d32', guessed)])).toEqual(['the table guessed']);
    expect(kinds([gm('a', "It's well past midnight, perhaps two or three hours before dawn.")])).toEqual([
      'the table guessed',
    ]);
    expect(kinds([gm('b', "The story hasn't said how long until dawn. It's night in Harrowgate.")])).toEqual([]);
    expect(kinds([gm('c', "The story hasn't established the time, so I cannot estimate how long until dawn.")])).toEqual([]);
  });

  it("finds the mate's act credited to Brannoc, who is the half-orc dockhand (10d60f88)", () => {
    const descriptions = {
      'Brannoc Two-Fists': 'A half-orc dockhand the size of a wardrobe, who starts the brawl over a crooked dice game.',
    };
    const helps =
      'Brannoc Two-Fists helps the half-orc dockhand up, supporting his injured arm, and they both limp toward the door.';
    expect(kinds([line('10d60f88', 'character', 'Brannoc Two-Fists', helps)], [], descriptions)).toEqual([
      'someone acts on themselves',
    ]);
    const shoves = 'Brakka Ironmantle shoves the half-orc dockhand back against the bar.';
    expect(kinds([line('b', 'character', 'Brakka Ironmantle', shoves)], [], descriptions)).toEqual([]);
    const says = 'Brannoc Two-Fists (to everyone): "Nobody calls the half-orc dockhand a cheat."';
    expect(kinds([line('c', 'character', 'Brannoc Two-Fists', says)], [], descriptions)).toEqual([]);
  });

  it('reads what the story calls someone from their description', () => {
    expect(descriptorOf('A half-orc dockhand the size of a wardrobe, who starts the brawl.')).toBe('half-orc dockhand');
    expect(descriptorOf('Description A thin, sallow man in a good coat.')).toBeNull();
    expect(descriptorOf('Barrel-armed landlady with a cudgel under the bar.')).toBeNull();
  });
});

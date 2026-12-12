// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it } from 'vitest';
import { type SavedLine, storyFaults } from './storyFaults';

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

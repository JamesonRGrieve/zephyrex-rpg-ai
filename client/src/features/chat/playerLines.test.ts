// @vitest-environment node
// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it } from 'vitest';
import cases from '../../../../contract/player-lines-cases.json';
import {
  type PlayerLine,
  bannersAsProse,
  beforeNarratorLine,
  dropStaleLocation,
  formatPlayerLines,
  lineSpeaker,
  locationLine,
  parsePlayerLines,
  stripMarkup,
  withoutMetaNotes,
} from './playerLines';

describe('the structured lines cases both twins run', () => {
  it.each(cases.parse_cases)('$name', ({ text, items }) => {
    expect(parsePlayerLines(text, cases.people)).toEqual(items);
  });
  it('reads a heading in how the party sees someone unnamed as theirs', () => {
    const alias = cases.alias_parse_case;
    expect(parsePlayerLines(alias.text, alias.people)).toEqual(alias.items);
  });
  it('formats what it parses', () => {
    expect(formatPlayerLines(cases.format_case.items as PlayerLine[], cases.people)).toBe(cases.format_case.text);
    const owned = cases.possessive_format_case;
    expect(formatPlayerLines(owned.items as PlayerLine[], cases.people)).toBe(owned.text);
    expect(parsePlayerLines(owned.text, cases.people)).toEqual(owned.items);
    // The operator's Missing Merchant, 2026-12-11: "The Barkeep She keeps her grip on A stranger's wrist".
    const pronoun = cases.pronoun_format_case;
    expect(formatPlayerLines(pronoun.items as PlayerLine[], cases.people)).toBe(pronoun.text);
    // A say text that carries its own quotes is stored with exactly one pair (chat d219ba90 05:33).
    const quoted = cases.quoted_format_case;
    expect(formatPlayerLines(quoted.items as PlayerLine[], quoted.people)).toBe(quoted.text);
    expect(formatPlayerLines(cases.target_format_case.items as PlayerLine[], cases.people)).toBe(
      cases.target_format_case.text,
    );
  });
  it.each(cases.location_cases.cases)('$name', ({ text, line }) => {
    expect(locationLine(text, cases.location_cases.locations)).toEqual(line);
  });
  it.each(cases.markup_cases)('$name', ({ text, plain }) => {
    expect(stripMarkup(text)).toBe(plain);
  });
  it.each(cases.speaker_cases)('the speaker of "$line"', ({ line, speaker }) => {
    expect(lineSpeaker(line, cases.people)).toBe(speaker);
  });
});

describe('a stale location line goes at save (the banner is server truth)', () => {
  it.each(cases.stale_location_cases)('$name', ({ text, current, kept }) => {
    expect(dropStaleLocation(text, current)).toBe(kept);
  });
});

describe('a banner with where it is', () => {
  it('matches and keeps the place, and reads as the whole', () => {
    expect(
      locationLine('[location: The Pale Tallow | Transit Levels, Desoleum]\nSmoke.', [
        { id: 'l1', name: 'The Pale Tallow' },
      ]),
    ).toEqual({
      name: 'The Pale Tallow',
      location_id: 'l1',
    });
    expect(dropStaleLocation('[location: The Pale Tallow | Desoleum]\nSmoke.', { name: 'The Pale Tallow' })).toContain(
      '[location:',
    );
  });
});

// The operator, 2026-11-25: "Garrows line is mangled" (chat 921f190d f846853b); twin of BeatSplit_test.
describe('formatPlayerLines with an action inside the speech', () => {
  const garrow = [{ id: 'g', name: 'Garrow Blackthorn' }];
  const say = (text: string) => ({
    speaker_id: 'g',
    kind: 'say' as const,
    manner: 'speak' as const,
    target_id: null,
    target_name: null,
    text,
  });
  it('splits it into speech, the speaker’s action and speech', () => {
    const said = '"We’re here. And because..." He glances back at the portrait. ", things that die badly come back."';
    expect(formatPlayerLines([say(said)], garrow).split('\n')).toEqual([
      'Garrow Blackthorn (to everyone): "We’re here. And because..."',
      'Garrow Blackthorn glances back at the portrait.',
      'Garrow Blackthorn (to everyone): "Things that die badly come back."',
    ]);
  });
  it('keeps plain speech in one pair of quotes', () => {
    expect(formatPlayerLines([say('"Stay close."')], garrow)).toBe('Garrow Blackthorn (to everyone): "Stay close."');
  });
});

describe("a voice reply before a line in the narrator's name (the server's _save_plain cut)", () => {
  it('ends at the first narrator line', () => {
    expect(beforeNarratorLine('"Hold the light steady."\nNarrator: The shadow recoils.')).toBe('"Hold the light steady."\n');
  });
  it("is empty when the reply opens in the narrator's name", () => {
    expect(beforeNarratorLine('Narrator: The shadow recoils.')).toBe('');
  });
  it('is the whole reply with no narrator line', () => {
    expect(beforeNarratorLine('"Narrator? No one narrates here."')).toBe('"Narrator? No one narrates here."');
  });
});

// PlayerLines_test's test_a_reply_line_in_an_assistants_voice_never_enters_the_story and the meta-note cases.
describe('withoutMetaNotes (PlayerLines.without_meta_notes)', () => {
  it("drops an unlabelled line in an assistant's voice, the narrator's label being no one's", () => {
    const reply = [
      "The riverman's cudgel cracks against the constable's shoulder.",
      "I'll continue with the next turn. Let me know what you'd like to do!",
      'Let me know if you want the rivermen to flee.',
      "Narrator: I'll describe the cellar next.",
    ].join('\n');
    expect(withoutMetaNotes(reply)).toBe("The riverman's cudgel cracks against the constable's shoulder.");
  });
  it('drops a line asking for a roll the VTT already made (scen188, 2026-12-12)', () => {
    expect(withoutMetaNotes('The blade bites deep.\nI need to roll for this attack.')).toBe('The blade bites deep.');
  });
  it('keeps speech under a name, whatever its words', () => {
    const spoken = 'Brakka Ironmantle: "I\'ll continue on my own, then."\nMags Thornbury: Let me know when you\'re paid up.';
    expect(withoutMetaNotes(spoken)).toBe(spoken);
  });
  it("drops a model's note, after a speaker header too, and keeps the story's own notes", () => {
    const reply = [
      'Ysolde\'s Rivermen (to everyone): "_Mechanical note: Brannoc is not a PC in this story; Ysolde is speaking to' +
        ' Brannoc Two-Fists, who is NPC-tagged."',
      '(OOC: the rivermen hold the quay)',
      'Ysolde\'s Rivermen (to Ysolde Varrin): "Aye, Mistress. We\'ll watch the quay."',
    ].join('\n');
    expect(withoutMetaNotes(reply)).toBe('Ysolde\'s Rivermen (to Ysolde Varrin): "Aye, Mistress. We\'ll watch the quay."');
    const kept =
      'Brakka Ironmantle (to Fennick Quill): "Note this: we leave at dawn."\nThe note: unsigned, smelling of tar.';
    expect(withoutMetaNotes(kept)).toBe(kept);
  });
});

describe('bannersAsProse', () => {
  // scen198: "Narrator: [location: Harrowgate Customs House | Harrowgate]" closed a voice's turn as raw markup.
  it('reads a banner as its place, and leaves other lines', () => {
    expect(bannersAsProse('[location: Harrowgate Customs House | Harrowgate]\nThe rain hammers the quay.')).toBe(
      'Harrowgate Customs House, Harrowgate.\nThe rain hammers the quay.',
    );
    expect(bannersAsProse('No banner [location: here] inside a line.')).toBe('No banner [location: here] inside a line.');
  });
});

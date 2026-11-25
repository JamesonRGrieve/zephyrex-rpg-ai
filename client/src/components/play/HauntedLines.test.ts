// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it } from 'vitest';
import { readLines } from './StructuredLines';

// The operator's 2026-11-25 chat 921f190d, as stored ("Missing action blocks still"): every character line reads as
// that character's actions and speech, none as plain text.
const NAMES = ['Thorne Ashby-Marsh', 'Lily Fairweather', 'Garrow Blackthorn', 'Seraphine Dusk'];
const STORED: [string, string][] = [
  [
    '277405e9',
    'Lily Fairweather sniffs the air and wrinkles her nose.\nLily Fairweather (to everyone): "It smells like... old books and something else. Something fun."',
  ],
  [
    '1859ae4f',
    "Garrow Blackthorn's hand rests on his bow.\nGarrow Blackthorn's eyes scan the hallway, lingering on the portrait above the stairs.",
  ],
  [
    '5e33d9a4',
    "Seraphine Dusk adjusts her holy symbol. She kneels briefly to press a palm to the dusty floorboards, feeling for cold spots or disturbances in the spiritual fabric of the place.\nSeraphine Dusk's expression remains neutral.",
  ],
  ['5c921141', "Seraphine Dusk's knuckles are white where he grips the doorframe.\nSeraphine Dusk doesn't step in."],
  [
    '4d23775f',
    'Lily Fairweather bounces on her heels, eyes wide with excitement despite the oppressive atmosphere.\nLily Fairweather (to everyone): "To spend the night in a genuine haunted manor! And maybe meet a ghost! Oh, this is wonderful."',
  ],
  ['4cef1439', "Garrow Blackthorn's fine black coat catches the candlelight."],
];

describe('the Haunted Manor lines as stored', () => {
  it.each(STORED)('%s reads as structured lines, each a do or a say', (_id, text) => {
    const lines = readLines(text, NAMES);
    expect(lines).not.toBeNull();
    expect((lines ?? []).map((line) => line.kind).filter((kind) => kind !== 'do' && kind !== 'say')).toEqual([]);
  });
});

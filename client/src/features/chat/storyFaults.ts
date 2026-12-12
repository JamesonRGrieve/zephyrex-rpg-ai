// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * The faults a story turn's saved lines can carry, each one the operator has met in play (the operator, 2026-12-11:
 * "Did you modify your tavern start test batch to test all of the defects that have been discovered ... we need to go
 * back to just running tavern start until it is PERFECT"). Pure and model-free; the live scenario suite runs it over
 * every turn's lines, so a fault fails the run however the model's decisions read.
 */
import { metaBreak, seatCut } from './voiceGuard';

export interface SavedLine {
  id: string;
  /** narrator, character, user, system… */
  role: string;
  /** Whose line it is (a character line's speaker), null for the narrator's. */
  speaker: string | null;
  text: string;
  /** ic, ooc, roll…: a roll line is the VTT's own ("Delia Marsh holds."), never the story's. */
  channel?: string | null;
}

export interface StoryFault {
  id: string;
  fault:
    | 'speech in the narration'
    | 'someone acts on themselves'
    | 'a stray word as a line'
    | 'out of the story'
    | 'a line said again'
    | 'the narrator acts for the seat'
    | 'a line under the wrong name';
  text: string;
}

const escaped = (text: string) => text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');

/**
 * A quotation of two words or more that opens a sentence (a capital) or asks or cries out: someone speaking. A label in
 * quotes within a sentence ("All marked "unpaid debts" or "illegal goods."", scen185's ledger) is no one's speech.
 */
const SPEECH = /["“](?:\p{Lu}[^"“”]*\s[^"“”]*|[^"“”]*\s[^"“”]*[?!…][^"“”]*)["”]/gu;

/** Something written, in the sentence before a quotation: what follows is read, not said (scen186's will in the box). */
const WRITTEN =
  /\b(?:paper|papers|letter|page|pages|ledger|inscription|scroll|parchment|deed|reads|written|writes|wrote|inked)\b[^.!?"“”]*[.!?:,]?\s*$/iu;

/** Whether a narrator's line holds someone's speech: a quotation that isn't read from something written. */
const speaks = (text: string): boolean =>
  [...text.matchAll(SPEECH)].some((found) => !WRITTEN.test(text.slice(Math.max(0, (found.index ?? 0) - 160), found.index)));

/**
 * Each fault in a turn's ``lines`` (``earlier``: the story's lines before it, for repeats). ``seat`` is the person's
 * character, ``cast`` everyone the story credits lines to.
 */
export function storyFaults(
  lines: readonly SavedLine[],
  seat: string | null,
  cast: readonly string[],
  earlier: readonly string[] = [],
): StoryFault[] {
  const faults: StoryFault[] = [];
  const seen = new Set(earlier.map((one) => one.trim()).filter((one) => one.length > 20));
  const names = [...new Set(cast.filter((name) => name.trim() !== ''))].sort((a, b) => b.length - a.length);
  for (const line of lines) {
    if (line.role !== 'narrator' && line.role !== 'character') continue;
    // The VTT's lines are the rules', not the story's (scen184: "Tobin Reddle holds." counted as a stray word).
    if ((line.channel ?? 'ic') !== 'ic') continue;
    const add = (fault: StoryFault['fault']) => faults.push({ id: line.id, fault, text: line.text });
    // The barkeep's "Evening. What'll it be?" left in the narrator's line (2026-12-11): speech is always someone's.
    if (line.role === 'narrator' && speaks(line.text)) add('speech in the narration');
    // "Inspector Mira Kettle's eyes flick to Inspector Mira Kettle" (2026-12-11): a pronoun made the wrong name.
    for (const name of names) {
      const own = new RegExp(`${escaped(name)}['’]s\\b[^.!?\\n]*\\b(?:to|at|toward|towards)\\s+${escaped(name)}\\b`, 'u');
      if (own.test(line.text)) {
        add('someone acts on themselves');
        break;
      }
    }
    // "Inspector Mira Kettle useless" (2026-12-11): emphasis inside a quotation saved as an action of one word.
    for (const row of line.text.split('\n')) {
      const credited = names.find((name) => row.startsWith(`${name} `));
      const word = credited === undefined ? '' : row.slice(credited.length).trim();
      // One verb is an action ("Saffi Lark giggles.", "Ysolde Varrin pauses.", scen186), but never the VTT's hold
      // copied into the story ("The Quay Watchman holds.") nor a word that isn't one ("useless", "Ironmantle.").
      const acts =
        /^\p{Ll}[\p{L}'’-]*s[.!?]$/u.test(word) && !/(?:less|ous|ss)[.!?]$/u.test(word) && !/^holds\b/u.test(word);
      if (credited !== undefined && /^[\p{L}'’-]+[.!?]?$/u.test(word) && !acts) {
        add('a stray word as a line');
        break;
      }
    }
    // "I'm cutting this scene short as it's derailing the roleplay" in Delphine's mouth (2026-12-11).
    if (metaBreak(line.text) !== null) add('out of the story');
    // The same line again, word for word (the Ilsa loop, 2026-12-11; run104's retold narration).
    // The seat's own line is the player's to repeat (scen183's jump-the-watchman: the same attack, round after round).
    const said = line.text.trim();
    // A scene's banner is shown again whenever the VTT returns to that scene (scen189's back-to-the-lantern, 2026-12-12).
    const banner = /^\[location:[^\]]*\]$/iu.test(said);
    if (said.length > 20 && !banner && seen.has(said) && (seat === null || line.speaker !== seat))
      add('a line said again');
    seen.add(said);
    // "The fog swallows the Halloway house as you descend the front steps." (2026-12-11).
    if (line.role === 'narrator' && seat !== null && seatCut(line.text, seat) !== line.text)
      add('the narrator acts for the seat');
    // Mira's "steps between Quentin and Delphine" saved as Delphine's line (2026-12-11).
    if (line.role === 'character' && line.speaker !== null) {
      const opener = names.find((name) => line.text.startsWith(name));
      if (opener !== undefined && opener !== line.speaker && !line.speaker.startsWith(opener))
        add('a line under the wrong name');
    }
  }
  return faults;
}

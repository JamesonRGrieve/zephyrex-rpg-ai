// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * The faults a story turn's saved lines can carry, each one the operator has met in play (the operator, 2026-12-11:
 * "Did you modify your tavern start test batch to test all of the defects that have been discovered ... we need to go
 * back to just running tavern start until it is PERFECT"). Pure and model-free; the live scenario suite runs it over
 * every turn's lines, so a fault fails the run however the model's decisions read.
 */
import { tableLines } from './outputFlags';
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
    | 'a line under the wrong name'
    | "the table's lines in the story"
    | 'the table guessed';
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
 * A guess the table GM made where the story has told nothing (scen202's "perhaps 8 to 10 hours", scen203's "I'd estimate
 * at least 4-5 hours" to the dawn bell; contract table.gm_prompt). "I cannot estimate" is no guess.
 */
const GUESS =
  /\b(?:I'?d (?:estimate|guess|say)|I would (?:estimate|guess|say)|my (?:best )?guess|perhaps|probably|roughly|approximately)\b|\b\d+\s*(?:-|–|to|or)\s*\d+\s*hours?\b/iu;

/**
 * What the story calls someone before their name is known, from their description ("A half-orc dockhand the size of a
 * wardrobe, who..." is the half-orc dockhand); null when it doesn't open "A" or "An".
 */
export function descriptorOf(description: string): string | null {
  const found = /^(?:Description\s+)?(?:A|An)\s+(.+?)(?=\s+(?:the|who|with|in|of|from|at|on|that|whose)\b|[,.;]|$)/iu.exec(
    description.trim(),
  );
  // Two words or more: one alone ("thin" of "A thin, sallow man") would find "the thin air".
  return found !== null && found[1].trim().split(/\s+/u).length >= 2 ? found[1].trim() : null;
}

/**
 * Each fault in a turn's ``lines`` (``earlier``: the story's lines before it, for repeats). ``seat`` is the person's
 * character, ``cast`` everyone the story credits lines to.
 */
export function storyFaults(
  lines: readonly SavedLine[],
  seat: string | null,
  cast: readonly string[],
  earlier: readonly string[] = [],
  /** Each person's description by name, for what the story calls them before their name is known (descriptorOf). */
  descriptions: Readonly<Record<string, string>> = {},
): StoryFault[] {
  const faults: StoryFault[] = [];
  const seen = new Set(earlier.map((one) => one.trim()).filter((one) => one.length > 20));
  const names = [...new Set(cast.filter((name) => name.trim() !== ''))].sort((a, b) => b.length - a.length);
  for (const line of lines) {
    if (line.role !== 'narrator' && line.role !== 'character') continue;
    const add = (fault: StoryFault['fault']) => faults.push({ id: line.id, fault, text: line.text });
    // The table GM's answer guesses what the story never told (scen203's ooc-dawn: "I'd estimate at least 4-5 hours").
    if (line.channel === 'gm') {
      if (line.role === 'narrator' && GUESS.test(line.text)) add('the table guessed');
      continue;
    }
    // The VTT's lines are the rules', not the story's (scen184: "Tobin Reddle holds." counted as a stray word).
    if ((line.channel ?? 'ic') !== 'ic') continue;
    // A roll or its stated outcomes written into the story (scen203: Delia Marsh speaking "[Roll] Fennick Quill tries to
    // remember...", then the narrator's "A natural 1: ..."): the table's lines are the table's alone.
    if (tableLines(line.text).length > 0) add("the table's lines in the story");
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
    // Someone acting on what the story called them before their name (scen203, 10d60f88: "Brannoc Two-Fists helps the
    // half-orc dockhand up", the mate's act credited to Brannoc, who is the half-orc dockhand). Speech aside.
    const called =
      line.role === 'character' && line.speaker !== null ? descriptorOf(descriptions[line.speaker] ?? '') : null;
    if (called !== null && !faults.some((one) => one.id === line.id && one.fault === 'someone acts on themselves')) {
      const acted = line.text.replace(/["“][^"“”]*["”]/gu, ' ');
      if (new RegExp(`\\bthe ${escaped(called)}\\b`, 'iu').test(acted)) add('someone acts on themselves');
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
    if (said.length > 20 && !banner && seen.has(said) && (seat === null || line.speaker !== seat)) add('a line said again');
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

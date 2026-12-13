// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * A narration saved as its lines (the page's narrateAfter, so the lite server can save a turn the same way once it
 * runs turns itself; the server's twin is BLL_AI_Chat._save_runs): the parts each line is, the cast's newcomers, and
 * the lines appended one after another, each under the last. Pure but for what the caller passes in (deps), so the
 * page and the lite server each save through their own reads and writes.
 */
import { type ActionPerson, type SavedPart, actedParts } from '~/features/chat/actionLines';
import { type NamedPerson, describedPeople } from '~/features/chat/naming';
import { partsOfRuns } from '~/features/chat/reformatRuns';
import type { ReformatRun } from '~/features/chat/replyStream';
import { type OutputFlag, withFlag } from '~/features/chat/outputFlags';
import { narrateSegments, rollEcho, unmarked } from '~/features/chat/voiceGuard';

/** One of the voiced cast: who a narration's parts may be credited to (never the seat's own character). */
export interface VoicedPerson extends ActionPerson {
  line?: string;
}

/**
 * The lines a narration is: the reformat model's runs when it sorted the prose (the operator, 2026-11-23); else the
 * reader's split, each person's action in it their action line (actedParts, the twin of ActionLines.py), the party
 * seeing whom they don't know by name as described (naming.ts), a moved action cut when multi-actor turns are off.
 */
export function narrationParts(
  result: { text: string; runs?: readonly ReformatRun[] },
  cast: readonly VoicedPerson[],
  seatName: string,
  naming: readonly NamedPerson[],
  solo: boolean,
): SavedPart[] {
  const parts =
    result.runs !== undefined
      ? partsOfRuns(result.runs, cast)
      : actedParts(
          narrateSegments(result.text, cast, seatName).filter((part) => part.text.trim() !== ''),
          describedPeople(cast, naming),
          solo,
        );
  return unmarkedParts(parts);
}

/**
 * The parts with the table's mark taken off (contract prompt.roll_mark: the table's, never the story's), every part
 * kept: one that only repeats a roll or its stated outcomes (the operator's Missing Merchant, 2026-12-13: "[Roll]
 * Inspector Mira Kettle: Persuasion (medium). Rolled 12 (10 on the die) against 15: fails." as the Barkeep's line) is
 * flagged on save (partFlags), never dropped.
 */
export function unmarkedParts(parts: readonly SavedPart[]): SavedPart[] {
  return parts.map((part) => ({ ...part, text: unmarked(part.text) })).filter((part) => part.text.trim() !== '');
}

/** What the save-time check finds in one part: the table's own roll line read back (table_line); null when nothing. */
export function partFlags(text: string, seat = ''): OutputFlag[] | null {
  return withFlag(null, 'table_line', rollEcho(text) ? [text] : [], seat);
}

/** The parts' speakers the chat's cast doesn't hold yet, once each, in order (a line's speaker must be in the cast). */
export function newcomers(parts: readonly SavedPart[], castIds: readonly string[]): string[] {
  return [
    ...new Set(
      parts.flatMap((part) => (part.speaker_id !== null && !castIds.includes(part.speaker_id) ? [part.speaker_id] : [])),
    ),
  ];
}

/** What saving a narration reads and writes, the page's or the lite server's. */
export interface SaveDeps<Line extends { id: string }> {
  /** The chat's cast as stored now (read afresh: within a round the one a page holds is stale). */
  castNow: () => Promise<readonly string[]>;
  /** The cast with these people added. */
  addToCast: (ids: readonly string[]) => Promise<void>;
  /** Someone the campaign doesn't know yet made a person of it (ensure_person); null when refused. */
  ensurePerson: (name: string, text: string) => Promise<string | null>;
  /** A line appended under `parentId`, the `index`th of the narration. */
  append: (part: { speaker_id: string | null; text: string }, parentId: string | null, index: number) => Promise<Line>;
  /** A new person joined the cast by speaking. */
  onNewPerson?: (id: string) => void;
}

/**
 * The parts saved, each under the last (the whole text as the narrator's when there are none), after the cast takes
 * in its newcomers in one update; an unnamed speaker made a person the first time they speak (the operator,
 * 2026-11-21), or named in their line when that is refused. The last line saved, or null when nothing was.
 */
export async function saveParts<Line extends { id: string }>(
  parts: readonly SavedPart[],
  text: string,
  parentId: string | null,
  castIds: readonly string[],
  deps: SaveDeps<Line>,
): Promise<Line | null> {
  const joining = newcomers(parts, castIds);
  if (joining.length > 0) {
    const stored = await deps.castNow();
    const missing = joining.filter((id) => !stored.includes(id));
    if (missing.length > 0) await deps.addToCast(missing);
  }
  let parent = parentId;
  let saved: Line | null = null;
  const all: readonly SavedPart[] = parts.length > 0 ? parts : [{ speaker_id: null, text }];
  for (const [index, found] of all.entries()) {
    const named = found.speaker_name;
    let part: { speaker_id: string | null; text: string } = found;
    if (found.speaker_id === null && typeof named === 'string' && named !== '') {
      const id = await deps.ensurePerson(named, found.text);
      part = id === null ? { speaker_id: null, text: `${named}: ${found.text}` } : { speaker_id: id, text: found.text };
      if (id !== null) deps.onNewPerson?.(id);
    }
    const line = await deps.append({ speaker_id: part.speaker_id, text: part.text }, parent, index);
    parent = line.id;
    saved = line;
  }
  return saved;
}

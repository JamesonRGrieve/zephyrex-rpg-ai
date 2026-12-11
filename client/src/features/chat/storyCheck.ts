// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * Story checks (the operator, 2026-11-28): a story line checked against the game's records by the decision model
 * (POST /v1/story_check, the server's StoryChecks.py). Problems are what the line gets wrong about the game (an AI
 * line is written once more with them named; the person's own line gets a notice); events are what the story did that
 * the records follow (the server applies what it can; the page acts on the rest). Null where no route answers (lite,
 * an older server) or nothing could be checked.
 */
import { csrfHeaders } from '@zephyrex/auth/lib/session';

export interface StoryProblem {
  check: string;
  reason: string;
  /** The inventory check's thing they don't carry, as one of the campaign's kinds of item (Add to inventory gives it). */
  item?: { id: string; name: string };
}

export interface StoryEvent {
  check: string;
  /** The record the event is about (an item, a clue, an objective, a test's slug, a person). */
  id?: string;
  name?: string;
  person_id?: string;
  change?: string;
  stance?: string;
  minutes?: number;
  /** Hit points an item's rules effect restored (a potion, through the VTT's use_item). */
  healing?: number;
  rest?: string | null;
  nudge?: string;
  applied?: boolean;
  /** A pickup of another person's item (contract story_checks.$theft): whose it was, and whether they saw it. */
  theft?: boolean;
  owner?: string;
  seen?: boolean;
  /**
   * Something taken that the records don't hold (contract item_finds): whether it would be here (here, luck or
   * absent), the chance in percent and the VTT's roll line when luck was rolled, whether the luck held, and the note
   * for an absent thing.
   */
  verdict?: 'here' | 'luck' | 'absent';
  chance?: number;
  roll_text?: string;
  lucky?: boolean;
  note?: string;
}

export interface StoryCheck {
  problems: StoryProblem[];
  events: StoryEvent[];
}

const text = (value: unknown): string | undefined => (typeof value === 'string' ? value : undefined);

/** The problems and events, from the route's answer; anything malformed is left out. */
export function readStoryCheck(answer: unknown): StoryCheck | null {
  const body = Object(Reflect.get(Object(answer), 'story_check')) as Record<string, unknown>;
  if (body.checked !== true) return null;
  const problems = (Array.isArray(body.problems) ? body.problems : []).flatMap((raw): StoryProblem[] => {
    const check = text(Reflect.get(Object(raw), 'check'));
    const reason = text(Reflect.get(Object(raw), 'reason'));
    const item = Object(Reflect.get(Object(raw), 'item')) as Record<string, unknown>;
    const named =
      typeof item.id === 'string' && typeof item.name === 'string' && item.id !== '' && item.name !== ''
        ? { item: { id: item.id, name: item.name } }
        : {};
    return check !== undefined && reason !== undefined ? [{ check, reason, ...named }] : [];
  });
  const events = (Array.isArray(body.events) ? body.events : []).flatMap((raw): StoryEvent[] => {
    const at = (key: string): unknown => Reflect.get(Object(raw), key);
    const check = text(at('check'));
    if (check === undefined) return [];
    const minutes = at('minutes');
    return [
      {
        check,
        ...(text(at('id')) === undefined ? {} : { id: text(at('id')) }),
        ...(text(at('name')) === undefined ? {} : { name: text(at('name')) }),
        ...(text(at('person_id')) === undefined ? {} : { person_id: text(at('person_id')) }),
        ...(text(at('change')) === undefined ? {} : { change: text(at('change')) }),
        ...(text(at('stance')) === undefined ? {} : { stance: text(at('stance')) }),
        ...(typeof minutes === 'number' ? { minutes } : {}),
        ...(typeof at('healing') === 'number' ? { healing: at('healing') as number } : {}),
        ...(text(at('rest')) === undefined ? {} : { rest: text(at('rest')) }),
        ...(text(at('nudge')) === undefined ? {} : { nudge: text(at('nudge')) }),
        applied: at('applied') === true,
        ...(['here', 'luck', 'absent'].includes(String(at('verdict')))
          ? { verdict: at('verdict') as 'here' | 'luck' | 'absent' }
          : {}),
        ...(typeof at('chance') === 'number' ? { chance: at('chance') as number } : {}),
        ...(text(at('roll_text')) === undefined ? {} : { roll_text: text(at('roll_text')) }),
        ...(typeof at('lucky') === 'boolean' ? { lucky: at('lucky') as boolean } : {}),
        ...(text(at('note')) === undefined ? {} : { note: text(at('note')) }),
        ...(at('theft') === true
          ? {
              theft: true,
              seen: at('seen') === true,
              ...(text(at('owner')) === undefined ? {} : { owner: text(at('owner')) }),
            }
          : {}),
      },
    ];
  });
  return { problems, events };
}

/** A line checked; `round` paces the flow checks (stall, spotlight). Null on any failure. */
export async function storyCheck(chatId: string, lineId: string, round: number): Promise<StoryCheck | null> {
  const response = await fetch('/api/v1/story_check', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...csrfHeaders('POST') },
    body: JSON.stringify({ story_check: { chat_id: chatId, line_id: lineId, round } }),
  }).catch(() => null);
  if (response === null || !response.ok) return null;
  return readStoryCheck(await response.json().catch(() => null));
}

/**
 * The inventory check's other answer (the operator, 2026-12-11): what the line has its speaker bring out becomes
 * theirs, one of the campaign's own kinds of item (POST /v1/story_check/carry). The kind's name when it was given;
 * null when nothing matched, nothing was given, or no route answers.
 */
export async function carryFromLine(
  chatId: string,
  lineId: string,
  speakerName: string,
  itemId = '',
): Promise<string | null> {
  const response = await fetch('/api/v1/story_check/carry', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...csrfHeaders('POST') },
    body: JSON.stringify({
      story_carry: { chat_id: chatId, line_id: lineId, speaker_name: speakerName, item_id: itemId },
    }),
  }).catch(() => null);
  if (response === null || !response.ok) return null;
  const body = Object(Reflect.get(Object(await response.json().catch(() => null)), 'story_carry')) as Record<
    string,
    unknown
  >;
  return body.applied === true && typeof body.name === 'string' && body.name !== '' ? body.name : null;
}

/** What a problem tells the model when the line is written again: every reason, one after another. */
export function storyNote(problems: readonly StoryProblem[]): string {
  return problems.map((problem) => problem.reason).join(' ');
}

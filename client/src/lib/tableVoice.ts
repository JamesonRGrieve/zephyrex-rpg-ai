// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * The table GM's own voice, guarded (contract table.voice; the operator, 2026-11-23: prod chat b93b668e
 * answered an out-of-game question as "Sergeant Horvec: …" and as "Understood. I'll pause here…"). An
 * answer that opens with a speaker's label or as an assistant is flagged; the client asks again with
 * forbid {reason: "table_voice", note}. The twin of ai_chat/TableVoice.py, held to
 * contract/table-voice-cases.json.
 */
import { REASONING, TABLE } from '~/contract';
import { splitReasoning } from '~/features/prompt/assemble';

export interface TableVoiceProblem {
  kind: 'npc' | 'assistant' | 'story';
  name: string | null;
}

const LABEL = /^\s*([A-Z][\w'’.-]*(?: [A-Z][\w'’.-]*){0,4})\s*:\s+\S/u;
// A quotation of two words or more, and what follows it in its line (up to 40 characters). TableVoice.py's twin.
const QUOTE_AFTER = /["\u201c][^"\u201c\u201d\n]*\s[^"\u201c\u201d\n]*["\u201d]([^"\u201c\n]{0,40})/gu;

/** The answer's problem: opening as a character (a `Name:` label other than the GM's own) or as an assistant. */
export function tableVoiceProblem(text: string): TableVoiceProblem | null {
  const thinks = REASONING.pairs.some(([opening]) => text.includes(opening as string));
  const answer = (thinks ? splitReasoning(text).reply : text).trim();
  const first = answer.split('\n').find((line) => line.trim() !== '') ?? '';
  const label = LABEL.exec(first);
  const allowed = new Set(TABLE.voice.allowed_labels.map((one) => one.toLowerCase()));
  if (label?.[1] !== undefined && !allowed.has(label[1].toLowerCase())) return { kind: 'npc', name: label[1] };
  const opening = first.trim().toLowerCase();
  if (TABLE.voice.assistant_openings.some((word) => opening.startsWith(word))) return { kind: 'assistant', name: null };
  // Someone in the story speaking (contract table.voice.$told): a quotation with a speech verb just after it.
  const verbs = new RegExp(`\\b(?:${TABLE.voice.told_verbs.map(escaped).join('|')})\\b`, 'iu');
  for (const quoted of answer.matchAll(QUOTE_AFTER)) {
    if (verbs.test(quoted[1] ?? '')) return { kind: 'story', name: null };
  }
  return null;
}

function escaped(word: string): string {
  return word.replace(/[.*+?^${}()|[\]\\]/gu, '\\$&');
}

/** What the retry is told: the wrong voice, by name when it was a character. */
export function tableVoiceNote(problem: TableVoiceProblem): string {
  if (problem.kind === 'npc') return TABLE.voice.npc_note.replaceAll('{{name}}', problem.name ?? 'someone');
  return problem.kind === 'story' ? TABLE.voice.told_note : TABLE.voice.assistant_note;
}

/**
 * A story turn's voice gone out of the story (live run 4, chat aa050327: "I'll roll for both characters …
 * I'll describe their actions next."): opening as an assistant or the player's helper, or under a
 * User/Assistant label. A character's `Name:` label is a story turn's own form, never flagged here.
 */
export function storyVoiceProblem(text: string): TableVoiceProblem | null {
  const thinks = REASONING.pairs.some(([opening]) => text.includes(opening as string));
  const answer = (thinks ? splitReasoning(text).reply : text).trim();
  const first = answer.split('\n').find((line) => line.trim() !== '') ?? '';
  const label = LABEL.exec(first);
  const labels = new Set(TABLE.voice.story_labels.map((one) => one.toLowerCase()));
  if (label?.[1] !== undefined && labels.has(label[1].toLowerCase())) return { kind: 'assistant', name: label[1] };
  // The words after a name's label too (run99's chaos run: "Austin: I'll narrate what happens next."): an agent's aside
  // under anyone's name is never the story. TableVoice.py's twin.
  const spoken = label === null ? first : first.slice(first.indexOf(':') + 1);
  const openings = [...TABLE.voice.assistant_openings, ...TABLE.voice.agent_openings];
  // After a label only the narrating asides count: "Brakka: I'll roll the barrel" or "Mags: Of course" is speech.
  const narrating = TABLE.voice.agent_openings.filter((word) => word.includes('narrat'));
  if (
    openings.some((word) => first.trim().toLowerCase().startsWith(word)) ||
    narrating.some((word) => spoken.trim().toLowerCase().startsWith(word))
  )
    return { kind: 'assistant', name: null };
  return null;
}

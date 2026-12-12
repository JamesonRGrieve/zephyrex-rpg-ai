// @vitest-environment node
// SPDX-License-Identifier: AGPL-3.0-or-later
/** A person the party doesn't know by name is shown by their description (contract/naming-cases.json). */
import { describe, expect, it } from 'vitest';
import cases from '../../../../contract/naming-cases.json';
import promptCases from '../../../../contract/prompt-cases.json';
import { type PromptInput, assemblePrompt } from '~/features/prompt/assemble';
import { type ActionRun, actionLines } from './actionLines';
import { type NamedPerson, caption, describedPeople, hiddenNames, namingFor, shownName, shownText } from './naming';

const cast = cases.cast as NamedPerson[];

describe('naming (contract/naming-cases.json)', () => {
  it.each(cases.shown)('%s is shown as %s', (name, shown) => {
    expect(shownName(name, cast)).toBe(shown);
  });

  // The operator's Missing Merchant, 2026-12-11: the barkeep and a stranger both read as "a stranger".
  it.each(cases.nothing_known.shown)('%s is shown as %s when nothing is known', (name, shown) => {
    expect(shownName(name, cases.nothing_known.cast)).toBe(shown);
  });

  it.each(cases.captions)('caption %j', (text, shown) => {
    expect(caption(text)).toBe(shown);
  });

  it.each(cases.texts)('the story the model reads: %s', (text, shown) => {
    expect(shownText(text, cast)).toBe(shown);
  });

  it.each(cases.role_names.texts)('a role name in the story: %s', (text, shown) => {
    expect(shownText(text, cases.role_names.cast as NamedPerson[])).toBe(shown);
  });

  it('makes a description an alias', () => {
    expect(describedPeople(cases.people, cast).map((one) => one.aliases)).toEqual(cases.described_aliases);
  });

  it('stores a line the narrator writes by description by name', () => {
    const runs = [
      {
        speaker_id: null,
        speaker_name: null,
        lines: [
          { kind: 'narrate', manner: null, target_id: null, target_name: null, text: 'The hooded woman sets down her cup.' },
        ],
      },
    ] as unknown as ActionRun[];
    const { runs: out } = actionLines(runs, describedPeople(cases.people, cast));
    expect(out.map((run) => [run.speaker_id, run.lines.map((line) => line.kind)])).toEqual([['del', ['do']]]);
  });

  it('reads the history back naming no one the party does not know', () => {
    const one = cases.prompt;
    const characters = promptCases.characters as unknown as Record<string, PromptInput['characters'][number]>;
    const result = assemblePrompt({
      characters: one.characters.flatMap((key) => characters[key] ?? []),
      speaker_id: one.speaker_id,
      persona: one.persona,
      author_note: '',
      history: one.history as unknown as PromptInput['history'],
      context_tokens: 8192,
      max_tokens: 400,
      naming: one.naming as NamedPerson[],
    });
    expect(result.messages.filter((message) => message.role !== 'system')).toEqual(one.history_out);
    // The whole prompt: the cast and narrator rules, every card and lore entry.
    expect(one.absent.filter((name) => result.messages.some((message) => message.content.includes(name)))).toEqual([]);
  });

  it('names the world as the party may: known when the party knows of them, everyone without the read', () => {
    const world = [
      { id: 'del', kind: 'person', name: 'Delphine Halloway', unnamed_as: 'the hooded woman' },
      { id: 'q', kind: 'person', name: 'Quentin Ashford', unnamed_as: 'a tall man' },
      { id: 'inn', kind: 'location', name: 'The Gilded Gull' },
    ];
    expect(namingFor(world, ['q'])).toEqual([
      { id: 'del', name: 'Delphine Halloway', unnamed_as: 'the hooded woman', known: false },
      { id: 'q', name: 'Quentin Ashford', unnamed_as: 'a tall man', known: true },
    ]);
    expect(namingFor(world, null).every((one) => one.known)).toBe(true);
  });
});

// The narrator voices everyone, so it holds the names the party hasn't learned (the operator, 2026-11-26).
describe('hiddenNames (contract/naming-cases.json hidden)', () => {
  it('lists each person known only by sight, as shown and by name', () => {
    expect(hiddenNames(cast, cases.hidden.template)).toBe(cases.hidden.text);
    expect(hiddenNames(cases.hidden.known_cast as NamedPerson[], cases.hidden.template)).toBe('');
  });
});

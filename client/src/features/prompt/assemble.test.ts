// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it } from 'vitest';
import cases from '../../../../contract/prompt-cases.json';
import { PROMPT } from '~/contract';
import {
  assemblePrompt,
  estimateTokens,
  narrateRule,
  type PromptCharacter,
  type PromptInput,
  splitReasoning,
  summaryPrompt,
  tableGmPrompt,
  expressionPrompt,
  pickOption,
  backgroundPicturePrompt,
  portraitPicturePrompt,
  scenePicturePrompt,
} from './assemble';

type CaseInput = Omit<PromptInput, 'characters'> & { characters: (keyof typeof cases.characters)[] };

const CHARACTERS: Record<string, PromptCharacter> = cases.characters;

describe('assemblePrompt (contract/prompt-cases.json)', () => {
  it.each(cases.cases)('$name', ({ input, messages, dropped }) => {
    const given = input as unknown as CaseInput;
    const result = assemblePrompt({ ...given, characters: given.characters.map((key) => CHARACTERS[key]) });
    expect(result.messages).toEqual(messages);
    expect(result.dropped).toBe(dropped);
  });

  it('refuses a speaker who is not in the chat', () => {
    expect(() =>
      assemblePrompt({
        characters: [CHARACTERS.ada],
        speaker_id: 'someone-else',
        persona: null,
        author_note: '',
        history: [],
        context_tokens: 8192,
        max_tokens: 400,
      }),
    ).toThrow('The speaker must be one of the chat’s characters');
  });

  it("nudges a group turn after the speaker's own line (Prompt.py's twin)", () => {
    // run104's brakka-narrative (chat 5b02e049): a narration after the narrator's own line looped on "Unknown.".
    // Said as a turn of its own, not a closing system message (contract prompt.$closing: the template wraps a system
    // message in place, so the reply would start after it).
    const nudge = { role: 'user', content: '([Write the next reply only as Narrator.])' };
    const asked = { role: 'user', channel: 'ic', speaker_character_id: null, content: 'Brakka runs for the cellar.' };
    const told = { role: 'narrator', channel: 'ic', speaker_character_id: null, content: 'The storm doors are unlocked.' };
    const own = { role: 'character', channel: 'ic', speaker_character_id: 'c-bram', content: "Soup's on." };
    const narrated = (history: unknown[], mode: PromptInput['mode'] = 'narrate') =>
      assemblePrompt({
        characters: [CHARACTERS.bram],
        speaker_id: 'c-bram',
        persona: null,
        author_note: '',
        history: history as PromptInput['history'],
        context_tokens: 8192,
        max_tokens: 400,
        mode,
      }).messages;
    expect(narrated([asked, told]).at(-1)).toEqual(nudge);
    const nudged = (messages: { content: string }[]) =>
      messages.some((message) => message.content.includes('[Write the next reply'));
    expect(nudged(narrated([told, asked]))).toBe(false);
    expect(nudged(narrated([asked, own], 'reply'))).toBe(false);
  });

  it("tells the seat's own check up to what it found (Prompt.py's twin)", () => {
    // scen198 fennick, chat 72a62f72: an Investigation that found the wire loop came back with Fennick opening the box
    // (contract prompt.$roll_seat_check). Someone else's roll gets no such clause.
    const clause = PROMPT.roll_seat_check.replaceAll('{{seat_name}}', 'Fennick Quill');
    const told = (roll: string) =>
      assemblePrompt({
        characters: [CHARACTERS.ada],
        speaker_id: CHARACTERS.ada.id,
        persona: { name: 'Fennick Quill', description: '' },
        author_note: '',
        history: [
          { role: 'user', channel: 'ic', speaker_character_id: null, content: 'I go over the lockbox.' },
          { role: 'system', channel: 'roll', speaker_character_id: null, content: roll },
        ] as PromptInput['history'],
        context_tokens: 8192,
        max_tokens: 400,
        mode: 'narrate',
      })
        .messages.map((message) => message.content)
        .join('\n');
    expect(told('[Roll] Fennick Quill: Investigation (easy). Rolled 21 (19 on the die) against 10: succeeds.')).toContain(
      clause,
    );
    expect(told('[Roll] Ada attacks the half-orc dockhand (rolled 3): miss.')).not.toContain(clause);
  });

  it('tells a roll as what the world does (Prompt.py\'s twin)', () => {
    // scen203, 2026-12-14: one failed lock pick told as "You work at it again" (contract prompt.$roll_world).
    const clause = PROMPT.roll_world.replaceAll('{{seat_name}}', 'Fennick Quill');
    const told = (persona: { name: string; description: string } | null) =>
      assemblePrompt({
        characters: [CHARACTERS.ada],
        speaker_id: CHARACTERS.ada.id,
        persona,
        author_note: '',
        history: [
          { role: 'user', channel: 'ic', speaker_character_id: null, content: 'I pick the lock.' },
          {
            role: 'system',
            channel: 'roll',
            speaker_character_id: null,
            content: '[Roll] Fennick Quill: Dexterity (medium). Rolled 4 (2 on the die) against 15: fails.',
          },
        ] as PromptInput['history'],
        context_tokens: 8192,
        max_tokens: 400,
        mode: 'narrate',
      })
        .messages.map((message) => message.content)
        .join('\n');
    expect(told({ name: 'Fennick Quill', description: '' })).toContain(clause);
    expect(told(null)).not.toContain('never you or');
  });

  it("tells the seat's own line as done (Prompt.py's twin)", () => {
    // The operator's Missing Merchant stab, chat f24fd2f9: the seat's character line never got the act clause
    // (contract prompt.$act_told), and Mira grabbed his wrist. A user line still gets it; another character's never.
    const clause = PROMPT.act_done.split('{{name}}')[1].split('{{line}}')[0];
    const told = (role: 'user' | 'character', speaker: string | null) =>
      assemblePrompt({
        characters: [CHARACTERS.ada],
        speaker_id: CHARACTERS.ada.id,
        persona: { id: 'p-quentin', name: 'Quentin Ashford', description: '' },
        author_note: '',
        history: [
          { role, channel: 'ic', speaker_character_id: speaker, content: 'Stabs the partner in the back.' },
        ] as PromptInput['history'],
        context_tokens: 8192,
        max_tokens: 400,
        mode: 'narrate',
      })
        .messages.map((message) => message.content)
        .join('\n');
    expect(told('character', 'p-quentin')).toContain(clause);
    expect(told('user', null)).toContain(clause);
    expect(told('character', CHARACTERS.ada.id)).not.toContain(clause);
  });

  it("holds a roll only until the seat's own next line (Prompt.py's twin)", () => {
    // The operator's Missing Merchant, chat f24fd2f9: Mira's Stealth roll was still "this round" 17 lines later.
    const clause = PROMPT.roll_stands.split('{{roll}}')[0];
    const rolled = {
      role: 'system',
      channel: 'roll',
      speaker_character_id: null,
      content: '[Roll] Ada: Stealth (medium). Rolled 16 (14 on the die) against 15: succeeds.',
    };
    const seat = { role: 'character', channel: 'ic', speaker_character_id: 'p-quentin', content: 'Looks at Ada.' };
    const after = { role: 'narrator', channel: 'ic', speaker_character_id: null, content: 'The room is quiet.' };
    const told = (history: unknown[]) =>
      assemblePrompt({
        characters: [CHARACTERS.ada],
        speaker_id: CHARACTERS.ada.id,
        persona: { id: 'p-quentin', name: 'Quentin Ashford', description: '' },
        author_note: '',
        history: history as PromptInput['history'],
        context_tokens: 8192,
        max_tokens: 400,
        mode: 'reply',
      })
        .messages.map((message) => message.content)
        .join('\n');
    expect(told([rolled, after])).toContain(clause);
    expect(told([rolled, seat, after])).not.toContain(clause);
  });

  it('estimates tokens from length, plus the per-message overhead', () => {
    expect(estimateTokens({ role: 'user', content: 'abcdefgh' })).toBe(6);
    expect(estimateTokens({ role: 'user', content: '' })).toBe(4);
  });
});

describe('summaryPrompt (contract/prompt-cases.json summary_cases)', () => {
  it.each(cases.summary_cases)('$name', ({ input, messages, dropped }) => {
    const given = input as unknown as CaseInput;
    const result = summaryPrompt({
      ...given,
      characters: given.characters.map((key) => CHARACTERS[key] as PromptCharacter),
    });
    expect(result.messages).toEqual(messages);
    expect(result.dropped).toBe(dropped);
  });
});

describe('splitReasoning (contract/prompt-cases.json reasoning_cases)', () => {
  it.each(cases.reasoning_cases)('$name', ({ text, reasoning, reply }) => {
    expect(splitReasoning(text)).toEqual({ reasoning, reply });
  });
});

describe('tableGmPrompt (contract/prompt-cases.json table_gm_cases)', () => {
  it.each(cases.table_gm_cases)('$name', ({ input, messages, dropped }) => {
    const given = input as unknown as CaseInput;
    const result = tableGmPrompt({
      ...given,
      characters: given.characters.map((key) => CHARACTERS[key] as PromptCharacter),
    });
    expect(result.messages).toEqual(messages);
    expect(result.dropped).toBe(dropped);
  });
});

describe('pickOption and expressionPrompt (contract/prompt-cases.json)', () => {
  it.each(cases.pick_cases)('$name', ({ answer, options, picked }) => {
    expect(pickOption(answer, options)).toBe(picked);
  });

  it('asks for one word from the options', () => {
    const { line, options, messages } = cases.expression_prompt_case;
    expect(expressionPrompt(line, options)).toEqual(messages);
  });
});

describe('portraitPicturePrompt and backgroundPicturePrompt (contract/prompt-cases.json)', () => {
  it.each(cases.portrait_cases)('portrait: $name', ({ character, asked, prompt }) => {
    expect(portraitPicturePrompt(character, asked)).toBe(prompt);
  });

  it.each(cases.background_cases)('background: $name', ({ input, scenario, asked, prompt }) => {
    const given = input as unknown as CaseInput;
    expect(
      backgroundPicturePrompt(
        { ...given, characters: given.characters.map((key) => CHARACTERS[key] as PromptCharacter) },
        scenario,
        asked,
      ),
    ).toBe(prompt);
  });
});

describe('scenePicturePrompt (contract/prompt-cases.json)', () => {
  it.each(cases.picture_cases)('$name', ({ input, prompt }) => {
    const given = input as unknown as CaseInput & { asked: string };
    expect(
      scenePicturePrompt(
        { ...given, characters: given.characters.map((key) => CHARACTERS[key] as PromptCharacter) },
        given.asked,
      ),
    ).toBe(prompt);
  });
});

describe('multi-actor turns off (the operator, 2026-11-24: each character turn or narrator one model call)', () => {
  it('the narrator voices no one', () => {
    const cast = [{ id: 'mira', name: 'Mira Kettle', description: 'An inspector.' }] as unknown as PromptCharacter[];
    const persona = { name: 'Brenna', description: '' } as Parameters<typeof narrateRule>[0];
    expect(narrateRule(persona, cast, true)).toContain(PROMPT.narrate_solo);
    expect(narrateRule(persona, cast, false)).not.toContain(PROMPT.narrate_solo);
  });
});

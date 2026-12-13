// @vitest-environment node
// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * A lite turn saved by lite (lib/liteTurnSave.ts), on the worker's database: a voice's reply is its own line under the
 * newest line below the turn's leaf, its name's label taken off; a narration is the narrator's; the table GM's answer is
 * one line on the gm channel; each is named in the `saved` frame.
 */
import { LOCAL_OWNER_ID } from '@zephyrex/lite';
import { NextRequest } from 'next/server';
import { beforeEach, describe, expect, it } from 'vitest';
import { POST as postCharacter } from '~/app/api/v1/character/route.lite';
import { POST as postChat } from '~/app/api/v1/chat/route.lite';
import type { LiteTurn } from '~/lib/generate';
import { saveLiteTurn } from '~/lib/liteTurnSave';
import { prisma } from '~/lib/prisma';
import { NO_WORLD } from '~/lib/wikiWorld';

beforeEach(async () => {
  await prisma.chatMessage.deleteMany();
  await prisma.chat.deleteMany();
  await prisma.character.deleteMany();
});

const none = { params: Promise.resolve({}) };

async function made(handler: typeof postCharacter, path: string, resource: string, fields: Record<string, unknown>) {
  const response = await handler(
    new NextRequest(`http://localhost/api${path}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ [resource]: fields }),
    }),
    none,
  );
  expect(response.status).toBe(201);
  return ((await response.json()) as Record<string, { id: string }>)[resource] as { id: string };
}

/** A chat of Mags and Corin, and a turn on it. */
async function setUp(turn: Partial<LiteTurn> = {}): Promise<LiteTurn> {
  const mags = await made(postCharacter, '/v1/character', 'character', { name: 'Mags Thornbury' });
  const corin = await made(postCharacter, '/v1/character', 'character', { name: 'Corin Ashvale' });
  const chat = await made(postChat, '/v1/chat', 'chat', { title: 'The Tavern', character_ids: [mags.id, corin.id] });
  return {
    ownerId: LOCAL_OWNER_ID,
    chatId: chat.id,
    leafId: null,
    mode: 'reply',
    speakerId: mags.id,
    cast: [
      { id: mags.id, name: 'Mags Thornbury', line: 'The landlady.' },
      { id: corin.id, name: 'Corin Ashvale', line: 'A young wizard.' },
    ],
    seatName: '',
    naming: [],
    multiActor: true,
    wiki: NO_WORLD,
    ...turn,
  };
}

/** The frames' text, read to the end. */
async function framesOf(frames: AsyncGenerator<Uint8Array>): Promise<string> {
  let text = '';
  for await (const frame of frames) text += new TextDecoder().decode(frame);
  return text;
}

const rows = (chatId: string) =>
  prisma.chatMessage.findMany({ where: { chatId }, orderBy: { createdAt: 'asc' } }).then((found) =>
    found.map((row) => ({
      id: row.id,
      parent: row.parentId,
      role: row.role,
      channel: row.channel,
      speaker: row.speakerCharacterId,
      text: (JSON.parse(String(row.swipes)) as string[])[0],
      flags: row.flags === null ? null : (JSON.parse(String(row.flags)) as { kind: string; spans: string[] }[]),
    })),
  );

describe('a lite turn saved by lite', () => {
  it("saves a voice's reply as their own line, under the newest line below the leaf, and names it", async () => {
    const turn = await setUp();
    const opening = await prisma.chatMessage.create({
      data: {
        chatId: turn.chatId,
        createdById: LOCAL_OWNER_ID,
        role: 'user',
        channel: 'ic',
        swipes: JSON.stringify(['Corin raises his hands.']),
        createdAt: new Date(Date.now() - 2000),
        updatedAt: new Date(Date.now() - 2000),
      },
    });
    const sent = await prisma.chatMessage.create({
      data: {
        chatId: turn.chatId,
        createdById: LOCAL_OWNER_ID,
        parentId: opening.id,
        role: 'user',
        channel: 'ic',
        swipes: JSON.stringify(['And sits.']),
        createdAt: new Date(Date.now() - 1000),
        updatedAt: new Date(Date.now() - 1000),
      },
    });
    const text = await framesOf(saveLiteTurn({ ...turn, leafId: opening.id }, 'Mags Thornbury: Not in my common room!'));
    const saved = await rows(turn.chatId);
    const line = saved.at(-1);
    expect(line).toMatchObject({
      parent: sent.id,
      role: 'character',
      speaker: turn.speakerId,
      text: 'Not in my common room!',
    });
    expect(text).toContain('event: saved');
    expect(text).toContain(String(line?.id));
  });

  it("saves a narration as the narrator's", async () => {
    const turn = await setUp({ mode: 'narrate', speakerId: null });
    await framesOf(saveLiteTurn(turn, 'Rain drums on the shutters.'));
    const saved = await rows(turn.chatId);
    expect(saved).toHaveLength(1);
    expect(saved[0]).toMatchObject({ role: 'narrator', speaker: null, channel: 'ic', text: 'Rain drums on the shutters.' });
  });

  it("saves the table GM's answer as one line on the gm channel, never split among the cast", async () => {
    const turn = await setUp({ mode: 'table', speakerId: null });
    await framesOf(saveLiteTurn(turn, 'Mags Thornbury is the landlady; Corin can ask her.'));
    const saved = await rows(turn.chatId);
    expect(saved).toEqual([
      expect.objectContaining({
        role: 'narrator',
        channel: 'gm',
        text: 'Mags Thornbury is the landlady; Corin can ask her.',
      }),
    ]);
  });

  // The server's SavePlain_test twins: kept as written, flagged (the operator, 2026-12-13: nothing is cut on its own).
  it("keeps a voice's line in the narrator's name, flagged", async () => {
    const turn = await setUp();
    await framesOf(saveLiteTurn(turn, '"Hold the light steady."\nNarrator: The shadow recoils.'));
    const saved = await rows(turn.chatId);
    expect(saved).toEqual([
      expect.objectContaining({
        role: 'character',
        speaker: turn.speakerId,
        text: '"Hold the light steady."\nThe shadow recoils.',
        flags: [expect.objectContaining({ kind: 'voice_narrated', spans: ['Narrator: The shadow recoils.'] })],
      }),
    ]);
  });

  it("keeps a voice's reply that opens in the narrator's name, flagged", async () => {
    const turn = await setUp();
    const text = await framesOf(saveLiteTurn(turn, 'Narrator: The shadow recoils.'));
    expect(await rows(turn.chatId)).toEqual([
      expect.objectContaining({ text: 'The shadow recoils.', flags: [expect.objectContaining({ kind: 'voice_narrated' })] }),
    ]);
    expect(text).toContain('event: saved');
  });

  // The server's test_a_reply_line_in_an_assistants_voice_never_enters_the_story (run100's pell, chat 8a8a8ef6): kept
  // on the saved line, flagged, and out of what the story model reads (assemble.ts storyTurns).
  it("keeps a line in an assistant's voice or a model's note in a narration, flagged", async () => {
    const turn = await setUp({ mode: 'narrate', speakerId: null });
    const reply = [
      "The riverman's cudgel cracks against the constable's shoulder.",
      "I'll continue with the next turn. Let me know what you'd like to do!",
      'Let me know if you want the rivermen to flee.',
      "Narrator: I'll describe the cellar next.",
      '_Mechanical note: Brannoc is not a PC in this story._',
    ].join('\n');
    await framesOf(saveLiteTurn(turn, reply));
    const saved = await rows(turn.chatId);
    const all = saved.map((one) => one.text).join('\n');
    expect(all).toContain("Let me know what you'd like to do!");
    expect(all).toContain('Mechanical note: Brannoc is not a PC in this story.');
    expect(saved[0]?.flags?.map((one) => one.kind)).toContain('stepped_out');
  });

  it("keeps a voice's reply that is only an assistant's aside, flagged", async () => {
    const turn = await setUp();
    const text = await framesOf(saveLiteTurn(turn, "Let me know what you'd like to do!"));
    expect(await rows(turn.chatId)).toEqual([
      expect.objectContaining({
        text: "Let me know what you'd like to do!",
        flags: [expect.objectContaining({ kind: 'stepped_out' })],
      }),
    ]);
    expect(text).toContain('event: saved');
  });
});

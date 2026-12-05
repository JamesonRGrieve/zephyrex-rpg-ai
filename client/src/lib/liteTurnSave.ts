// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * A lite turn saved by lite itself (asynchronous turns, step B; the operator, 2026-11-23: "on reconnecting the result is
 * there"), the twin of the server's server_save path in BLL_AI_Chat: the reply's lines appended under the newest line
 * below the turn's leaf, as the page's narrateAfter saved them (lib/saveTurn.ts), then `saved {messages}`, so the
 * page follows them and saves nothing itself.
 *
 * A narration is its parts (narrationParts: each present person's action their action line, the party seeing whom
 * they don't know by name as described); a voice's reply is one line up to any line in the narrator's name, its own
 * name's label taken off. Someone the
 * campaign doesn't know yet is made a person of it (ensureChatPerson), else their line keeps their name.
 */
import { latestLeaf } from '~/features/chat/branch';
import { beforeNarratorLine, withoutMetaNotes } from '~/features/chat/playerLines';
import { withoutSpeakerPrefix } from '~/features/chat/speakerPrefix';
import { event, ensureChatPerson, type LiteTurn } from '~/lib/generate';
import { prisma } from '~/lib/prisma';
import { chatMessages, chats } from '~/lib/rpgRecords';
import { narrationParts, saveParts } from '~/lib/saveTurn';

interface SavedLine {
  id: string;
  role: 'narrator' | 'character';
  speaker_character_id: string | null;
  text: string;
}

/** Where a turn's lines go: under the newest line below its leaf, so a line sent while it ran is followed. */
async function parentFor(turn: LiteTurn): Promise<string | null> {
  if (turn.leafId === null) return null;
  const rows = await prisma.chatMessage.findMany({
    where: { chatId: turn.chatId, createdById: turn.ownerId },
    orderBy: { createdAt: 'asc' },
    select: { id: true, parentId: true },
  });
  const tree = rows.map((row) => ({ id: row.id, parent_id: row.parentId }));
  return latestLeaf(tree, turn.leafId)?.id ?? turn.leafId;
}

/** The chat's cast as stored now. */
async function castNow(turn: LiteTurn): Promise<string[]> {
  const chat = await chats.find(turn.chatId, turn.ownerId);
  if (chat === null) return [];
  const ids = Reflect.get(chats.fields(chat), 'character_ids');
  return Array.isArray(ids) ? ids.map(String) : [];
}

/** The reply's lines saved, then the `saved` frame naming them; nothing when no line could be. */
export async function* saveLiteTurn(turn: LiteTurn, told: string): AsyncGenerator<Uint8Array> {
  const narrating = turn.mode === 'narrate' || turn.speakerId === null;
  const own = turn.speakerId === null ? undefined : turn.cast.find((one) => one.id === turn.speakerId);
  // A voice's reply ends where a line in the narrator's name begins, cut first, as the server's _save_plain does; then a
  // story reply loses any model's note and any line in an assistant's own voice, as the server's story_reply does (run100's
  // pell: "I'll continue with the next turn. Let me know what you'd like to do!" saved as the narrator's). The table GM's
  // answer is out of the story and kept whole. With nothing left, nothing is saved and no `saved` is said.
  const voiced = turn.mode === 'table' ? told : withoutMetaNotes(narrating ? told : beforeNarratorLine(told));
  if (voiced.trim() === '') return;
  // The table GM's answer is the GM's, one line on the gm channel (the server's _save_plain), never split among the cast.
  const parts =
    turn.mode === 'table'
      ? [{ speaker_id: null, text: told.trim() }]
      : narrating
        ? narrationParts(
            { text: voiced },
            turn.cast.map((one) => ({ id: one.id, name: one.name, line: one.line, description: one.line })),
            turn.seatName,
            turn.naming,
            !turn.multiActor,
          )
        : [{ speaker_id: turn.speakerId, text: withoutSpeakerPrefix(voiced, own?.name ?? '').trim() }];
  const saved: SavedLine[] = [];
  await saveParts<SavedLine>(parts, told.trim(), await parentFor(turn), await castNow(turn), {
    castNow: () => castNow(turn),
    addToCast: async (ids) => {
      const stored = await castNow(turn);
      const adding = ids.filter((id) => !stored.includes(id));
      if (adding.length === 0) return;
      await prisma.chat.updateMany({
        where: { id: turn.chatId, createdById: turn.ownerId },
        data: { characterIds: JSON.stringify([...stored, ...adding]) },
      });
    },
    ensurePerson: async (name, text) =>
      (await ensureChatPerson(turn.ownerId, turn.chatId, name, text, turn.wiki).catch(() => null))?.id ?? null,
    append: async (part, parent) => {
      const role = part.speaker_id === null ? ('narrator' as const) : ('character' as const);
      const input = chatMessages.createSchema.parse({
        chat_id: turn.chatId,
        parent_id: parent,
        role,
        channel: turn.mode === 'table' ? 'gm' : 'ic',
        speaker_character_id: part.speaker_id,
        swipes: [part.text],
        generated: true,
      });
      const row = await chatMessages.insert(turn.ownerId, input, new Date());
      const line = { id: row.id, role, speaker_character_id: part.speaker_id, text: part.text };
      saved.push(line);
      return line;
    },
  });
  if (saved.length > 0) yield event('saved', { messages: saved });
}

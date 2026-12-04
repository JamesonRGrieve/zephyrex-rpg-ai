// @vitest-environment node
// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * The generate route end to end against a real local HTTP server that answers as an
 * OpenAI-compatible endpoint does: the reply streams through, the model receives the assembled
 * prompt (and never the table talk), refusals come back as the framework's errors.
 */
import { createServer, type IncomingMessage, type Server } from 'node:http';
import type { AddressInfo } from 'node:net';
import { NextRequest } from 'next/server';
import { afterAll, beforeAll, beforeEach, describe, expect, it } from 'vitest';
import { LOCAL_OWNER_ID } from '@zephyrex/lite';
import { prisma } from '~/lib/prisma';
import { PICTURE } from '~/contract';
import { forgetWorlds } from '~/lib/wikiWorld';
import {
  completionsUrl,
  expression,
  generate,
  imagesUrl,
  inspectPrompt,
  gen,
  modelsUrl,
  picture,
  pictureOf,
  ping,
  summarize,
  translate,
  upstreamBody,
  withImages,
} from './generate';

interface Received {
  path: string;
  authorization: string | undefined;
  apikey?: string | undefined;
  agent?: string | undefined;
  body: { model: string; stream: boolean; messages: { role: string; content: string }[]; size?: string };
}

let server: Server;
let baseUrl = '';
const received: Received[] = [];
let answer: 'stream' | 'refuse' = 'stream';
/** The wiki's world entities the fake server answers GET /api/v1/world_entity with (the composed suite). */
let world: Record<string, unknown>[] | null = null;
/** The wiki's campaign documents the fake server answers GET /api/v1/campaign_document with (mapping item 4). */
let documents: Record<string, unknown>[] = [];
/** The wiki reads asked of the fake server, apart from the model calls in `received`. */
const worldAsked: string[] = [];

async function readBody(request: IncomingMessage): Promise<string> {
  const chunks: Buffer[] = [];
  for await (const chunk of request) chunks.push(chunk as Buffer);
  return Buffer.concat(chunks).toString('utf8');
}

beforeAll(async () => {
  server = createServer((request, response) => {
    void readBody(request).then((text) => {
      if ((request.url ?? '').startsWith('/api/v1/campaign_document')) {
        worldAsked.push(request.url ?? '');
        response
          .writeHead(200, { 'Content-Type': 'application/json' })
          .end(JSON.stringify({ campaign_documents: documents }));
        return;
      }
      if (/^\/api\/v1\/campaign\/[^/]+\/lore_search/u.test(request.url ?? '')) {
        // The wiki's hybrid lore search (lib/wikiWorld.ts loreSearch): nothing found here.
        worldAsked.push(request.url ?? '');
        response.writeHead(200, { 'Content-Type': 'application/json' }).end(JSON.stringify({ passages: [], methods: [] }));
        return;
      }
      if (/^\/api\/v1\/campaign\/[^/]+\/matching/u.test(request.url ?? '')) {
        // The wiki's relevance read (lib/wikiWorld.ts matching): nothing named here.
        worldAsked.push(request.url ?? '');
        response
          .writeHead(200, { 'Content-Type': 'application/json' })
          .end(JSON.stringify({ world_entities: [], matched: {} }));
        return;
      }
      if (/^\/api\/v1\/campaign\/[^/]+\/known_names/u.test(request.url ?? '')) {
        // Whom the party knows by name (lib/wikiWorld.ts knownNames): no read here, so everyone is known.
        worldAsked.push(request.url ?? '');
        response.writeHead(404).end('{}');
        return;
      }
      if (/^\/api\/v1\/campaign\/[^/]+\/framing/u.test(request.url ?? '')) {
        // The wiki campaign's own framing (lib/wikiWorld.ts framing): none here.
        worldAsked.push(request.url ?? '');
        response.writeHead(404).end('{}');
        return;
      }
      if ((request.url ?? '').startsWith('/api/v1/world_entity')) {
        worldAsked.push(request.url ?? '');
        if (world === null) response.writeHead(404).end('{}');
        else
          response
            .writeHead(200, { 'Content-Type': 'application/json' })
            .end(JSON.stringify({ world_entities: world, next: null }));
        return;
      }
      received.push({
        path: request.url ?? '',
        authorization: request.headers.authorization,
        apikey: request.headers.apikey as string | undefined,
        agent: request.headers['client-agent'] as string | undefined,
        // A poll (GET) has no body.
        body: (text === '' ? {} : JSON.parse(text)) as Received['body'],
      });
      if (answer === 'refuse') {
        response.writeHead(401).end('{"error":"bad key"}');
        return;
      }
      // AI Horde (A48): a job, then its status, done at the first poll.
      if ((request.url ?? '').endsWith('/v2/generate/text/async')) {
        response.writeHead(202, { 'Content-Type': 'application/json' }).end(JSON.stringify({ id: 'job-1' }));
        return;
      }
      if ((request.url ?? '').endsWith('/v2/generate/text/status/job-1')) {
        response
          .writeHead(200, { 'Content-Type': 'application/json' })
          .end(JSON.stringify({ done: true, generations: [{ text: 'Aye, captain.' }] }));
        return;
      }
      if ((request.url ?? '').endsWith('/images/generations')) {
        // A drawn picture (A30): a one-pixel PNG.
        response
          .writeHead(200, { 'Content-Type': 'application/json' })
          .end(JSON.stringify({ data: [{ b64_json: 'iVBORw0KGgo=' }] }));
        return;
      }
      response.writeHead(200, { 'Content-Type': 'text/event-stream' });
      for (const piece of ['“Mind ', 'the coolant.”']) {
        response.write(`data: ${JSON.stringify({ choices: [{ delta: { content: piece } }] })}\n\n`);
      }
      response.end('data: [DONE]\n\n');
    });
  });
  await new Promise<void>((resolve) => server.listen(0, '127.0.0.1', resolve));
  baseUrl = `http://127.0.0.1:${(server.address() as AddressInfo).port}/v1`;
});

afterAll(async () => {
  await new Promise((resolve) => server.close(resolve));
});

beforeEach(async () => {
  // Each test's world read whole (lib/wikiWorld.ts keeps a campaign's world between turns).
  forgetWorlds();
  received.length = 0;
  worldAsked.length = 0;
  world = null;
  documents = [];
  answer = 'stream';
  await prisma.chatMessage.deleteMany();
  await prisma.chat.deleteMany();
  await prisma.character.deleteMany();
  await prisma.modelEndpoint.deleteMany();
  // The data bank and sprites read every document and sprite of the owner: none may carry over.
  await prisma.dataDocument.deleteMany();
  await prisma.characterExpression.deleteMany();
});

const stamp = () => ({ createdById: LOCAL_OWNER_ID, updatedAt: new Date() });

async function seed(withEndpoint = true) {
  const ada = await prisma.character.create({ data: { ...stamp(), name: 'Ada', description: '{{char}} is an engineer.' } });
  if (withEndpoint)
    await prisma.modelEndpoint.create({
      data: { ...stamp(), name: 'Local', baseUrl, model: 'tiny', apiKey: 'k-1', isDefault: true },
    });
  // The composed suite: a chat's characters are wiki persons in its wiki campaign, which the fake
  // server answers for the wiki's world_entity resource.
  world = [{ id: ada.id, kind: 'person', name: 'Ada', summary: '{{char}} is an engineer.', deleted: false }];
  const chat = await prisma.chat.create({
    data: { ...stamp(), title: 'Chat', characterIds: JSON.stringify([ada.id]), campaignId: 'test-world' },
  });
  const ooc = await prisma.chatMessage.create({
    data: { ...stamp(), chatId: chat.id, role: 'user', channel: 'ooc', swipes: '["brb, coffee"]' },
  });
  const line = await prisma.chatMessage.create({
    data: { ...stamp(), chatId: chat.id, parentId: ooc.id, role: 'user', swipes: '["I hand her the spanner."]' },
  });
  return { ada, chat, line };
}

function call(body: unknown) {
  // At the fake server's origin, so the wiki's world_entity resource is read from it.
  return new NextRequest(`${new URL(baseUrl).origin}/api/v1/ai_chat/generate`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
}

async function events(response: Response): Promise<string> {
  return response.text();
}

describe('POST /v1/ai_chat/generate', () => {
  it('streams the reply and gives the model the prompt without table talk', async () => {
    const { chat, line } = await seed();
    const response = await generate(call({ generate: { chat_id: chat.id, leaf_id: line.id } }));
    expect(response.headers.get('content-type')).toContain('text/event-stream');
    const text = await events(response);
    expect(text).toContain('event: delta\ndata: {"text":"“Mind "}');
    expect(text).toContain('event: done\ndata: {"dropped":0}');

    expect(received).toHaveLength(1);
    const [sent] = received;
    expect(sent?.path).toBe('/v1/chat/completions');
    expect(sent?.authorization).toBe('Bearer k-1');
    expect(sent?.body).toMatchObject({ model: 'tiny', stream: true });
    const contents = sent?.body.messages.map((message) => message.content) ?? [];
    expect(contents[0]).toContain('Ada is an engineer.');
    expect(contents).toContain('I hand her the spanner.');
    expect(contents.join('\n')).not.toContain('brb, coffee');
  });

  it('asks for a model endpoint first (409)', async () => {
    const { chat } = await seed(false);
    const response = await generate(call({ generate: { chat_id: chat.id, leaf_id: null } }));
    expect(response.status).toBe(409);
    expect(await response.json()).toMatchObject({ detail: { code: 'no_model_endpoint' } });
  });

  it("asks another of the person's models for this turn when named, to compare (AP4)", async () => {
    const { chat, line } = await seed();
    const other = await prisma.modelEndpoint.create({ data: { ...stamp(), name: 'Big', baseUrl, model: 'big' } });
    await events(await generate(call({ generate: { chat_id: chat.id, leaf_id: line.id, endpoint_id: other.id } })));
    expect(received.at(-1)?.body.model).toBe('big');
    const missing = await generate(call({ generate: { chat_id: chat.id, leaf_id: line.id, endpoint_id: 'not-mine' } }));
    expect(missing.status).toBe(404);
  });

  it('asks the AI Horde as a job and streams its answer like any reply (A48)', async () => {
    const { chat, line } = await seed(false);
    await prisma.modelEndpoint.create({
      data: {
        ...stamp(),
        name: 'Horde',
        baseUrl: `${baseUrl.replace(/\/v1$/, '')}/api`,
        model: 'koboldcpp/tiny',
        api: 'horde',
        isDefault: true,
      },
    });
    const response = await generate(call({ generate: { chat_id: chat.id, leaf_id: line.id } }));
    const text = await events(response);
    expect(text).toContain('event: delta\ndata: {"text":"Aye, captain."}');
    const [submit, poll] = received;
    expect(submit?.path).toBe('/api/v2/generate/text/async');
    expect(submit?.apikey).toBe('0000000000');
    expect(submit?.agent).toBe('zephyrex-rpg-ai:0.1:self-hosted');
    expect(submit?.body).toMatchObject({ models: ['koboldcpp/tiny'], params: { max_length: expect.any(Number) } });
    expect(Reflect.get(Object(submit?.body), 'prompt')).toEqual(expect.stringContaining('I hand her the spanner.'));
    expect(poll?.path).toBe('/api/v2/generate/text/status/job-1');
  }, 15_000);

  it('answers 502 when the model refuses, 404 for an unknown chat and 422 for a bad request', async () => {
    const { chat } = await seed();
    answer = 'refuse';
    expect((await generate(call({ generate: { chat_id: chat.id, leaf_id: null } }))).status).toBe(502);
    expect((await generate(call({ generate: { chat_id: 'missing', leaf_id: null } }))).status).toBe(404);
    expect((await generate(call({ chat_id: chat.id }))).status).toBe(422);
    expect((await generate(call({ generate: { chat_id: chat.id, leaf_id: 'not-in-chat' } }))).status).toBe(422);
  });
});

describe('World Info in a reply', () => {
  // Mapping item 3: no persona store; the seat's wiki person speaks. Fails until removed with the store.
  it.fails('speaks as the persona locked to the character, its description at its depth (audit gap 9)', async () => {
    await prisma.chatLoreState.deleteMany();
    await prisma.persona.deleteMany();
    const { ada, chat, line } = await seed();
    await prisma.persona.create({
      data: {
        ...stamp(),
        name: 'Sam',
        description: '{{user}} is a new deckhand.',
        descriptionPosition: 'depth',
        descriptionDepth: 1,
        descriptionRole: 'user',
        characterIds: JSON.stringify([ada.id]),
      },
    });
    const response = await inspectPrompt(call({ generate: { chat_id: chat.id, leaf_id: line.id } }));
    const { prompt } = (await response.json()) as { prompt: { messages: { role: string; content: string }[] } };
    expect(prompt.messages[0]?.content).not.toContain('Sam is a new deckhand.');
    expect(prompt.messages).toContainEqual(
      expect.objectContaining({ role: 'user', content: 'Sam: Sam is a new deckhand.' }),
    );
    await prisma.persona.deleteMany();
  });

  it('runs over the chat’s wiki campaign through the wiki’s API, and keeps a sticky entry’s timer', async () => {
    await prisma.chatLoreState.deleteMany();
    const { chat, line } = await seed();
    await prisma.chat.update({ where: { id: chat.id }, data: { campaignId: 'wiki-world' } });
    world = [
      ...(world ?? []),
      {
        id: 'w1',
        kind: 'location',
        name: 'The Kestrel’s Hold',
        aliases: [],
        keywords: ['spanner'],
        summary: 'The Kestrel’s spanners are cursed.',
        deleted: false,
        lore: { sticky: 2 },
      },
      {
        id: 'w2',
        kind: 'location',
        name: 'Coffee House',
        aliases: ['coffee'],
        summary: 'never: only table talk says coffee',
        deleted: false,
      },
    ];
    // The wiki's resource is this app's own: the request comes to the fake server's origin.
    const origin = new URL(baseUrl).origin;
    const response = await generate(
      new NextRequest(`${origin}/api/v1/ai_chat/generate`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ generate: { chat_id: chat.id, leaf_id: line.id } }),
      }),
    );
    await events(response);
    world = null;
    expect(
      worldAsked.some((path) => path.startsWith('/api/v1/world_entity?campaign_id=wiki-world&include_setting=false')),
    ).toBe(true);
    const system = received[0]?.body.messages[0]?.content ?? '';
    expect(system).toContain('The Kestrel’s spanners are cursed.');
    expect(system).not.toContain('never: only table talk says coffee');

    const saved = await prisma.chatLoreState.findUnique({ where: { chatId: chat.id } });
    expect(Object.values(JSON.parse(saved?.state ?? '{}') as Record<string, { sticky_until: number }>)).toEqual([
      { sticky_until: 3, cooldown_until: 0 },
    ]);
  });
});

describe('POST /v1/ai_chat/prompt', () => {
  it('shows what the model would be given, with token estimates, without asking it or moving the lore timers', async () => {
    await prisma.chatLoreState.deleteMany();
    const { chat, line } = await seed();
    const response = await inspectPrompt(call({ generate: { chat_id: chat.id, leaf_id: line.id } }));
    expect(response.status).toBe(200);
    const body = (await response.json()) as {
      prompt: { messages: { role: string; content: string; tokens: number }[]; tokens: number; dropped: number };
    };
    expect(body.prompt.messages.at(-1)).toMatchObject({ role: 'user', content: 'I hand her the spanner.' });
    expect(body.prompt.tokens).toBe(body.prompt.messages.reduce((total, message) => total + message.tokens, 0));
    expect(received).toHaveLength(0);
    expect(await prisma.chatLoreState.count()).toBe(0);
  });

  it('sends the endpoint’s extra request fields, never over the conversation’s own', async () => {
    const { chat, line } = await seed();
    await prisma.modelEndpoint.updateMany({
      data: { extraBody: JSON.stringify({ reasoning_effort: 'none', temperature: 0.1, stream: false }) },
    });
    await events(await generate(call({ generate: { chat_id: chat.id, leaf_id: line.id } })));
    const body = received[0]?.body as Record<string, unknown>;
    expect([body.reasoning_effort, body.temperature, body.model, body.stream]).toEqual(['none', 0.1, 'tiny', true]);
  });

  it('answers /gen after the chat’s prompt and /genraw alone, writing nothing (audit gap 5)', async () => {
    const { chat, line } = await seed();
    const before = await prisma.chatMessage.count();
    const asked = (raw: boolean) =>
      gen(
        new NextRequest(`${new URL(baseUrl).origin}/api/v1/ai_chat/gen`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ gen: { chat_id: chat.id, leaf_id: line.id, prompt: 'Name a port.', raw } }),
        }),
      );
    expect(await (await asked(false)).json()).toEqual({ gen: { text: '“Mind the coolant.”' } });
    // The instruction reaches the model before the person's last line (systemOrder.ts: some templates
    // drop a trailing system message).
    expect(received[0]?.body.messages.at(-2)).toEqual({ role: 'system', content: 'Name a port.' });
    expect(received[0]?.body.messages.at(-1)?.role).toBe('user');
    expect(received[0]?.body.messages.length).toBeGreaterThan(2);
    await asked(true);
    expect(received[1]?.body.messages).toEqual([{ role: 'user', content: 'Name a port.' }]);
    expect(await prisma.chatMessage.count()).toBe(before);
  });

  it('asks for the person’s own line when impersonating', async () => {
    const { chat, line } = await seed();
    const response = await inspectPrompt(call({ generate: { chat_id: chat.id, leaf_id: line.id, mode: 'impersonate' } }));
    const body = (await response.json()) as { prompt: { messages: { content: string }[] } };
    expect(body.prompt.messages.at(-1)?.content).toContain("Write User's next reply");
    expect((await inspectPrompt(call({ generate: { chat_id: chat.id, mode: 'sing' } }))).status).toBe(422);
  });
});

describe('POST /v1/ai_chat/summarize', () => {
  it('asks the model to summarise the branch’s story, table talk left out, and writes nothing', async () => {
    const { chat, line } = await seed();
    const response = await summarize(call({ generate: { chat_id: chat.id, leaf_id: line.id } }));
    expect(response.status).toBe(200);
    expect(await response.json()).toEqual({ summary: { text: '“Mind the coolant.”', dropped: 0 } });
    expect(received[0]?.body.messages[1]?.content).toBe('User: I hand her the spanner.');
    expect((await prisma.chat.findUniqueOrThrow({ where: { id: chat.id } })).summary).toBe('');
  });

  it('reads a saved summary into the prompt, and answers 502 when the model refuses', async () => {
    const { chat, line } = await seed();
    await prisma.chat.update({ where: { id: chat.id }, data: { summary: 'They met in the engine room.' } });
    const inspected = (await (await inspectPrompt(call({ generate: { chat_id: chat.id, leaf_id: line.id } }))).json()) as {
      prompt: { messages: { content: string }[] };
    };
    expect(
      inspected.prompt.messages[0]?.content.endsWith('Summary of the story so far:\nThey met in the engine room.'),
    ).toBe(true);
    answer = 'refuse';
    expect((await summarize(call({ generate: { chat_id: chat.id } }))).status).toBe(502);
  });
});

describe('POST /v1/ai_chat/translate', () => {
  it('asks the chat’s model for the translation and answers with it', async () => {
    const { chat } = await seed();
    const response = await translate(call({ translate: { chat_id: chat.id, text: 'Bonjour.', language: 'English' } }));
    expect(response.status).toBe(200);
    expect(await response.json()).toEqual({
      translate: { chat_id: chat.id, text: '“Mind the coolant.”', language: 'English' },
    });
    expect(received[0]?.body.messages).toEqual([
      {
        role: 'system',
        content:
          "Translate the user's text into English. Keep its meaning, tone, names and any *action* markup. Write only the translation.",
      },
      { role: 'user', content: 'Bonjour.' },
    ]);
    expect((await translate(call({ translate: { chat_id: chat.id, text: '' } }))).status).toBe(422);
  });
});

describe('the data bank', () => {
  it('puts the wiki campaign’s documents the story is about into the prompt, in name order (mapping item 4)', async () => {
    const { chat, line } = await seed();
    documents = [
      { id: 'd2', kind: 'journal', name: 'Tools', text: 'The spanner rack is by the hatch.' },
      { id: 'd1', kind: 'person', name: 'Ada', text: 'Ada keeps her own spanner.' },
      { id: 'd3', kind: 'journal', name: 'Food', text: 'Bram cooks stew.' },
    ];
    const body = (await (await inspectPrompt(call({ generate: { chat_id: chat.id, leaf_id: line.id } }))).json()) as {
      prompt: { messages: { content: string }[] };
    };
    const system = body.prompt.messages[0]?.content ?? '';
    expect(system).toContain('Notes that may be relevant:\nAda keeps her own spanner.\n\nThe spanner rack is by the hatch.');
    expect(worldAsked.some((path) => path.startsWith(`/api/v1/campaign_document?campaign_id=test-world`))).toBe(true);
    expect(system).not.toContain('stew');
  });
});

describe('the table GM and the pause', () => {
  it('answers table talk as the GM, and a paused table gets no story turn but still its GM', async () => {
    const { chat, line } = await seed();
    const question = await prisma.chatMessage.create({
      data: { ...stamp(), chatId: chat.id, parentId: line.id, role: 'user', channel: 'gm', swipes: '["Can I search it?"]' },
    });
    await prisma.chat.update({
      where: { id: chat.id },
      data: { paused: true, tableNotes: JSON.stringify([{ kind: 'house_rule', text: 'Crits explode.' }]) },
    });
    const refused = await generate(call({ generate: { chat_id: chat.id, leaf_id: question.id } }));
    expect(refused.status).toBe(409);
    expect(await refused.json()).toMatchObject({ detail: { code: 'paused' } });
    const table = await inspectPrompt(call({ generate: { chat_id: chat.id, leaf_id: question.id, mode: 'table' } }));
    const body = (await table.json()) as { prompt: { messages: { role: string; content: string }[] } };
    expect(body.prompt.messages[0]?.content).toContain('House rule: Crits explode.');
    expect(body.prompt.messages.at(-1)).toEqual({
      role: 'user',
      content: 'User: Can I search it?',
      tokens: expect.any(Number),
    });
    expect((await generate(call({ generate: { chat_id: chat.id, leaf_id: question.id, mode: 'table' } }))).status).toBe(200);
  });
});

describe('models by role (A27)', () => {
  it('sends a summary to the narrator tier, never a summary-only model, and replies to the default', async () => {
    // Contract endpoint_tier (the operator, 2026-12-04: Qwen's work moved off the summary model).
    const { chat, line } = await seed();
    await prisma.modelEndpoint.create({
      data: { ...stamp(), name: 'Summaries', baseUrl, model: 'small', roles: JSON.stringify(['summary']) },
    });
    await summarize(call({ generate: { chat_id: chat.id, leaf_id: line.id } }));
    expect(received.at(-1)?.body.model).toBe('tiny');
    await (await generate(call({ generate: { chat_id: chat.id, leaf_id: line.id } }))).text();
    expect(received.at(-1)?.body.model).toBe('tiny');
    await prisma.modelEndpoint.create({
      data: { ...stamp(), name: 'Story', baseUrl, model: 'storyteller', roles: JSON.stringify(['story']) },
    });
    await summarize(call({ generate: { chat_id: chat.id, leaf_id: line.id } }));
    expect(received.at(-1)?.body.model).toBe('storyteller');
  });
});

describe('the prompt manager', () => {
  it('lays the system text out as the chat’s preset says, with the chat’s own system prompt', async () => {
    const { chat, line } = await seed();
    const layout = [
      { id: 'description', enabled: true, max_tokens: null },
      { id: 'main', enabled: true, max_tokens: 2 },
    ];
    const preset = await prisma.generationPreset.create({
      data: {
        ...stamp(),
        name: 'Layout',
        temperature: 0.7,
        topP: 1,
        topK: 0,
        repetitionPenalty: 1,
        maxTokens: 200,
        contextTokens: 4096,
        promptLayout: JSON.stringify(layout),
      },
    });
    await prisma.chat.update({
      where: { id: chat.id },
      data: { presetId: preset.id, systemPrompt: 'Narrate {{char}} closely.' },
    });
    const response = await inspectPrompt(call({ generate: { chat_id: chat.id, leaf_id: line.id } }));
    const body = (await response.json()) as { prompt: { messages: { content: string }[] } };
    expect(body.prompt.messages[0]?.content).toBe('Ada is an engineer.\n\nNarrate');
  });
});

describe('completionsUrl', () => {
  it('appends /chat/completions once, whatever the trailing slashes', () => {
    expect(completionsUrl('http://h:1/v1')).toBe('http://h:1/v1/chat/completions');
    expect(completionsUrl('http://h:1/v1//')).toBe('http://h:1/v1/chat/completions');
    expect(completionsUrl('http://h:1/v1/chat/completions')).toBe('http://h:1/v1/chat/completions');
  });

  it('points a text API at /completions, whichever path it was given', () => {
    expect(completionsUrl('http://h:1/v1', 'text')).toBe('http://h:1/v1/completions');
    expect(completionsUrl('http://h:1/v1/chat/completions', 'text')).toBe('http://h:1/v1/completions');
    expect(completionsUrl('http://h:1/v1/completions', 'text')).toBe('http://h:1/v1/completions');
    expect(completionsUrl('http://h:1/v1/completions')).toBe('http://h:1/v1/chat/completions');
  });
});

describe('withImages', () => {
  it('adds the pictures to the last user message as content parts, and leaves the rest alone', () => {
    const messages = [
      { role: 'system' as const, content: 'You are Ada.' },
      { role: 'user' as const, content: 'Old line.' },
      { role: 'assistant' as const, content: 'Hi.' },
      { role: 'user' as const, content: 'What is this?' },
    ];
    expect(withImages(messages, [])).toEqual(messages);
    expect(withImages(messages, ['data:image/png;base64,AAAA'])).toEqual([
      ...messages.slice(0, 3),
      {
        role: 'user',
        content: [
          { type: 'text', text: 'What is this?' },
          { type: 'image_url', image_url: { url: 'data:image/png;base64,AAAA' } },
        ],
      },
    ]);
  });
});

describe('POST /v1/ai_chat/expression (A4)', () => {
  it('names no sprite for a character without any, without asking a model', async () => {
    const { ada, chat } = await seed();
    const response = await expression(call({ expression: { chat_id: chat.id, character_id: ada.id, text: 'Hello.' } }));
    expect(await response.json()).toEqual({ expression: { label: null } });
    expect(received).toHaveLength(0);
  });

  // Sprites are character-card records; they become attachments on the wiki person. Fails until then.
  it.fails('asks the model to choose among the character’s own labels, and keeps to them', async () => {
    const { ada, chat } = await seed();
    for (const label of ['joy', 'anger'])
      await prisma.characterExpression.create({
        data: { ...stamp(), characterId: ada.id, label, image: 'data:image/png;base64,AAAA' },
      });
    const response = await expression(
      call({ expression: { chat_id: chat.id, character_id: ada.id, text: '*grins* We made it!' } }),
    );
    // The stub model answers “Mind the coolant.”: no label, so none is invented.
    expect(await response.json()).toEqual({ expression: { label: null } });
    expect(received.at(-1)?.body.messages[0]?.content).toContain('Words: anger, joy');
  });
});

describe('POST /v1/ai_chat/picture (A30)', () => {
  it('finds the drawing address, and keeps only a picture it can store', () => {
    expect(imagesUrl('http://h:1/v1/chat/completions')).toBe('http://h:1/v1/images/generations');
    expect(pictureOf({ data: [{ b64_json: 'AAAA' }] })).toBe('data:image/png;base64,AAAA');
    expect(pictureOf({ data: [{ url: 'data:image/webp;base64,AAAA' }] })).toBe('data:image/webp;base64,AAAA');
    expect(pictureOf({ data: [{ url: 'https://elsewhere.example/a.png' }] })).toBeNull();
    expect(pictureOf({ error: 'no' })).toBeNull();
  });

  it('is drawn only by a model set to draw, from the last story turns', async () => {
    const { chat, line } = await seed();
    const asked = { picture: { chat_id: chat.id, leaf_id: line.id } };
    const refused = await picture(call(asked));
    expect(refused.status).toBe(409);
    expect(await refused.json()).toMatchObject({ detail: { code: 'no_image_model' } });
    expect(received).toHaveLength(0);

    await prisma.modelEndpoint.create({
      data: { ...stamp(), name: 'Painter', baseUrl, model: 'paint', roles: '["image"]' },
    });
    const drawn = await picture(call(asked));
    expect(drawn.status).toBe(200);
    expect(await drawn.json()).toEqual({
      picture: {
        prompt: 'An illustration of this scene: User: I hand her the spanner.',
        image: 'data:image/png;base64,iVBORw0KGgo=',
      },
    });
    expect(received.at(-1)?.path).toBe('/v1/images/generations');
    expect(received.at(-1)?.body.model).toBe('paint');
  });
});

describe('POST /v1/ai_chat/picture: portraits and backgrounds', () => {
  it('draws a portrait with no chat, and a background from the place the chat is set', async () => {
    const { ada, chat } = await seed();
    // The place is the wiki location the story names last, else the chat's own scenario.
    await prisma.chat.update({
      where: { id: chat.id },
      data: { groupSettings: JSON.stringify({ scenario: 'A rusted orbital dock.' }) },
    });
    await prisma.modelEndpoint.create({
      data: { ...stamp(), name: 'Painter', baseUrl, model: 'paint', roles: '["image"]', imageSize: '1024x1024' },
    });
    const portrait = await picture(call({ picture: { kind: 'portrait', character_id: ada.id } }));
    expect(portrait.status).toBe(200);
    expect(received.at(-1)?.body.size).toBe('1024x1024');
    expect(((await portrait.json()) as { picture: { prompt: string } }).picture.prompt).toBe(
      `${PICTURE.portrait_prefix}Ada. Ada is an engineer.`,
    );
    const background = await picture(call({ picture: { kind: 'background', chat_id: chat.id } }));
    expect(background.status).toBe(200);
    expect(((await background.json()) as { picture: { prompt: string } }).picture.prompt).toBe(
      `${PICTURE.background_prefix}A rusted orbital dock.`,
    );
    for (const bad of [{ kind: 'portrait' }, { kind: 'background' }, { kind: 'mural', chat_id: chat.id }]) {
      expect((await picture(call({ picture: bad }))).status).toBe(422);
    }
  });
});

describe('the model check (A28)', () => {
  it('finds the models list beside the completions', () => {
    expect(modelsUrl('http://h:1/v1/')).toBe('http://h:1/v1/models');
    expect(modelsUrl('http://h:1/v1/chat/completions')).toBe('http://h:1/v1/models');
  });

  it('says a server that cannot be reached is down, as an answer and not an error', async () => {
    const endpoint = await prisma.modelEndpoint.create({
      data: { ...stamp(), name: 'Gone', baseUrl: 'http://127.0.0.1:9/v1', model: 'x' },
    });
    const response = await ping(call({ ping: { endpoint_id: endpoint.id } }));
    expect(response.status).toBe(200);
    expect(await response.json()).toMatchObject({
      ping: { ok: false, status: null, detail: 'The server could not be reached' },
    });
    expect((await ping(call({ ping: { endpoint_id: 'nope' } }))).status).toBe(404);
  });
});

describe('upstreamBody', () => {
  const sampler = {
    temperature: 0.7,
    top_p: 1,
    top_k: 0,
    repetition_penalty: 1,
    max_tokens: 100,
    context_tokens: 2048,
    stop: ['END'],
    prompt_layout: [],
  };
  const messages = [
    { role: 'user' as const, content: 'Hi.' },
    { role: 'assistant' as const, content: 'Hel' },
  ];

  it('sends logit bias and guidance only when the preset sets them', () => {
    const endpoint = {
      base_url: 'http://h',
      model: 'm',
      api_key: '',
      api: 'chat' as const,
      instruct_template: 'chatml' as const,
    };
    expect(upstreamBody(endpoint, sampler, messages, 'reply')).not.toHaveProperty('logit_bias');
    const extras = upstreamBody(
      endpoint,
      { ...sampler, logit_bias: { '50256': -100 }, negative_prompt: 'purple prose', guidance_scale: 1.5 },
      messages,
      'reply',
    );
    expect(extras).toMatchObject({ logit_bias: { '50256': -100 }, negative_prompt: 'purple prose', guidance_scale: 1.5 });
  });

  it('sends a chat API the messages and the preset’s stops', () => {
    const body = upstreamBody(
      { base_url: 'http://h', model: 'm', api_key: '', api: 'chat', instruct_template: 'chatml' },
      sampler,
      messages,
      'reply',
    );
    expect(body).toMatchObject({ messages, stop: ['END'] });
    expect(body).not.toHaveProperty('prompt');
  });

  it('sends a text API one prompt in its template, the continued reply left open, with the template’s stops too', () => {
    const body = upstreamBody(
      { base_url: 'http://h', model: 'm', api_key: '', api: 'text', instruct_template: 'chatml' },
      sampler,
      messages,
      'continue',
    );
    expect(body.prompt).toBe('<|im_start|>user\nHi.<|im_end|>\n<|im_start|>assistant\nHel');
    expect(body.stop).toEqual(['END', '<|im_end|>']);
    expect(body).not.toHaveProperty('messages');
  });
});

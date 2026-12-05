// @vitest-environment node
// SPDX-License-Identifier: AGPL-3.0-or-later
/** A campaign's world is read whole once, then only its changes (lib/wikiWorld.ts, the server's world_entities_page). */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { WORLD_IDLE_MS, forgetWorlds, wikiReader } from './wikiWorld';

const asked: URLSearchParams[] = [];
let answers: (() => Response)[] = [];

function rows(...entities: { id: string; name: string; deleted?: boolean }[]): () => Response {
  return () => Response.json({ world_entities: entities.map((one) => ({ kind: 'person', ...one })), next: null });
}

beforeEach(() => {
  forgetWorlds();
  asked.length = 0;
  answers = [];
  vi.stubGlobal('fetch', async (url: string) => {
    asked.push(new URL(url).searchParams);
    return (answers.shift() ?? rows())();
  });
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

const reader = () => wikiReader(new Request('http://lite.test/api/v1/ai_chat/generate', { headers: { cookie: 'a=1' } }));

describe('the world cache', () => {
  it('reads the campaign whole, then only what changed since, merged by id', async () => {
    answers = [rows({ id: 'a', name: 'Mags' }, { id: 'b', name: 'Corin' }), rows({ id: 'b', name: 'Corin Ashvale' })];
    expect((await reader().campaign('c1')).map((one) => one.name)).toEqual(['Mags', 'Corin']);
    expect(asked[0]?.get('since')).toBeNull();
    expect((await reader().campaign('c1')).map((one) => one.name)).toEqual(['Mags', 'Corin Ashvale']);
    expect(asked[1]?.get('since')).not.toBeNull();
  });

  it('keeps a tombstone, as the server does, for its readers to leave out', async () => {
    answers = [rows({ id: 'a', name: 'Mags' }), rows({ id: 'a', name: 'Mags', deleted: true })];
    await reader().campaign('c1');
    expect(await reader().campaign('c1')).toEqual([{ kind: 'person', id: 'a', name: 'Mags', deleted: true }]);
  });

  it('keeps what it had when a read fails, and forgets a campaign that is refused', async () => {
    answers = [
      rows({ id: 'a', name: 'Mags' }),
      () => new Response('', { status: 500 }),
      () => new Response('', { status: 404 }),
    ];
    await reader().campaign('c1');
    expect((await reader().campaign('c1')).map((one) => one.id)).toEqual(['a']);
    expect(await reader().campaign('c1')).toEqual([]);
    await reader().campaign('c1');
    expect(asked[3]?.get('since')).toBeNull();
  });

  it('forgets a world left unread for WORLD_IDLE_MS', async () => {
    vi.useFakeTimers();
    answers = [rows({ id: 'a', name: 'Mags' }), rows({ id: 'b', name: 'Corin' })];
    await reader().campaign('c1');
    vi.advanceTimersByTime(WORLD_IDLE_MS);
    expect((await reader().campaign('c1')).map((one) => one.id)).toEqual(['b']);
    expect(asked[1]?.get('since')).toBeNull();
  });

  it('keeps one access apart from another', async () => {
    answers = [rows({ id: 'a', name: 'Mags' }), rows({ id: 'b', name: 'Corin' })];
    await reader().campaign('c1');
    const other = wikiReader(new Request('http://lite.test/x', { headers: { cookie: 'b=2' } }));
    expect((await other.campaign('c1')).map((one) => one.id)).toEqual(['b']);
    expect(asked[1]?.get('since')).toBeNull();
  });
});

describe('the lite sheet (vttLite dice/sheet)', () => {
  it("reads the system, gear and spells from the VTT's sheet, unwrapped", async () => {
    answers = [
      () =>
        Response.json({
          sheet: {
            person_id: 'p1',
            system: 'srd-5e',
            has_sheet: false,
            gear: [{ id: 'g1', item_id: 'i1', name: 'Rope', quantity: 1 }],
            abilities: [{ trait_id: null, slug: 'message', name: 'Message', kind: 'spell' }],
          },
        }),
    ];
    expect(await reader().sheet('p1')).toEqual({
      system: 'srd-5e',
      gear: [{ name: 'Rope' }],
      abilities: [{ name: 'Message', kind: 'spell' }],
    });
  });

  it('is null for no person (404), and a system it has no pack for is null', async () => {
    answers = [() => new Response('{}', { status: 404 }), () => Response.json({ sheet: { system: null } })];
    expect(await reader().sheet('nobody')).toBeNull();
    expect(await reader().sheet('p2')).toEqual({ system: null, gear: [], abilities: [] });
  });
});

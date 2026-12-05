// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * The wiki's world entities, read for World Info (the composed suite, docs/DESIGN.md) through the
 * wiki's own REST resource, as the API contract: GET /api/v1/world_entity?campaign_id=&include_setting=true,
 * paged, the campaign's records and its setting's canon. Never the wiki's tables. Without the wiki
 * (no such route), there is no world lore.
 */
import { WORLD_LORE } from '~/contract';
import type { CampaignFraming } from '~/features/prompt/campaignFraming';
import type { CastEntity } from '~/features/prompt/worldCast';

/**
 * The wiki's world entities: a campaign's (with its setting's canon), and specific ones by id (a
 * sandbox's persons from other campaigns; GET /api/v1/world_entity?ids=, wiki world_entities_by_id).
 * None that can't be read.
 */
export interface WorldReader {
  campaign: (campaignId: string) => Promise<CastEntity[]>;
  byIds: (ids: readonly string[]) => Promise<CastEntity[]>;
  /** A campaign's documents for the data bank (mapping item 4; GET /api/v1/campaign_document). */
  documents: (campaignId: string) => Promise<WikiDocument[]>;
  /** The campaign's clock advanced (GM only; POST /api/v1/campaign/{id}/clock), or null when refused. */
  advanceClock: (campaignId: string, minutes: number, reason: string) => Promise<WikiClock | null>;
  /** A person moved (GM only; POST /api/v1/person_move); false when refused. */
  movePerson: (personId: string, locationId: string, reason: string) => Promise<boolean>;
  /** The turn's lore passages from the wiki's hybrid search (POST /api/v1/campaign/{id}/lore_search); [] without. */
  loreSearch: (campaignId: string, text: string) => Promise<{ name?: string; text?: string }[]>;
  /** The records a text names, campaign and setting canon, through the wiki's key index; [] without. */
  matching: (campaignId: string, text: string) => Promise<CastEntity[]>;
  /** A campaign's own framing (GET /api/v1/campaign/{id}/framing); null without one. */
  framing: (campaignId: string) => Promise<CampaignFraming | null>;
  /** The persons any PC of the party knows the name of (GET /api/v1/campaign/{id}/known_names); null without the read. */
  knownNames: (campaignId: string) => Promise<string[] | null>;
  /** Someone the narrator voiced, made a GM-only npc (POST /api/v1/campaign/{id}/person); null when refused. */
  ensurePerson: (
    campaignId: string,
    name: string,
    summary: string,
  ) => Promise<{ id: string; name: string; created: boolean } | null>;
  /** A character card imported as the person's own wiki person (POST /api/v1/campaign/card_person); null when refused. */
  cardPerson: (card: Record<string, unknown>) => Promise<{ person_id: string; campaign_id: string } | null>;
  /** A person's sheet from the VTT's lite edition (POST /api/v1/dice/sheet, vttLite); null without one. */
  sheet: (personId: string) => Promise<CharacterSheet | null>;
}

/**
 * A person's sheet as the VTT's character_sheet gives it, as far as rpg-ai reads it: the campaign's system, what they
 * carry and what they know (spells are kind "spell"). In lite has_sheet is false (no ability scores): it isn't a gate.
 */
export interface CharacterSheet {
  system: string | null;
  gear: { name: string }[];
  abilities: { name: string; kind: string }[];
}

/** The wiki's campaign clock: minutes from day 1, 00:00, as its day and "HH:MM". */
export interface WikiClock {
  minutes: number;
  day: number;
  time: string;
}

export interface WikiDocument {
  id: string;
  kind: string;
  name: string;
  text: string;
}

export const NO_WORLD: WorldReader = {
  campaign: async () => [],
  byIds: async () => [],
  documents: async () => [],
  loreSearch: async () => [],
  matching: async () => [],
  framing: async () => null,
  knownNames: async () => null,
  advanceClock: async () => null,
  movePerson: async () => false,
  ensurePerson: async () => null,
  cardPerson: async () => null,
  sheet: async () => null,
};

/** How long a campaign's world is kept unread before it's forgotten: the server's WORLD_IDLE_SECONDS. */
export const WORLD_IDLE_MS = 900_000;

/** Each campaign's world as last read, by the reader's access and campaign: when, and its entities by id. */
const WORLDS = new Map<string, { since: string; readAt: number; byId: Map<string, CastEntity> }>();

function forgetIdleWorlds(now: number): void {
  for (const [key, world] of WORLDS) if (now - world.readAt >= WORLD_IDLE_MS) WORLDS.delete(key);
}

/** Every campaign's world forgotten (tests). */
export function forgetWorlds(): void {
  WORLDS.clear();
}

/** A reader that asks this app's own wiki resource, with the request's cookies (the caller's access). */
export function wikiReader(request: Request): WorldReader {
  const origin = new URL(request.url).origin;
  const cookie = request.headers.get('cookie');
  const ask = async (query: URLSearchParams): Promise<{ rows: CastEntity[]; next: string | null } | 'refused' | null> => {
    const answer = await fetch(`${origin}/api/v1/world_entity?${query.toString()}`, {
      headers: cookie === null ? {} : { cookie },
      signal: request.signal,
    }).catch(() => null);
    if (answer !== null && (answer.status === 403 || answer.status === 404)) return 'refused';
    if (answer === null || !answer.ok) return null;
    const body: unknown = await answer.json().catch(() => null);
    const rows: unknown = Reflect.get(Object(body), 'world_entities');
    if (!Array.isArray(rows)) return null;
    const next: unknown = Reflect.get(Object(body), 'next');
    return { rows: rows as CastEntity[], next: typeof next === 'string' && next !== '' ? next : null };
  };
  const campaign = async (campaignId: string) => {
    // The campaign's records changed since the last read are read and merged in (the server's world_entities_page):
    // a turn reads the whole campaign only once, then its changes.
    const key = `${cookie ?? ''}\u0000${campaignId}`;
    const now = Date.now();
    forgetIdleWorlds(now);
    const cached = WORLDS.get(key);
    if (cached !== undefined) cached.readAt = now;
    // Taken before reading, so a change made while the pages are read is read again next time.
    const askedAt = new Date(now).toISOString();
    const found: CastEntity[] = [];
    let after: string | null = null;
    for (let page = 0; page < WORLD_LORE.max_pages; page += 1) {
      // The campaign's own records only: a setting's canon comes by relevance (matching), never in bulk.
      const query = new URLSearchParams({
        campaign_id: campaignId,
        include_setting: 'false',
        limit: String(WORLD_LORE.page_limit),
        ...(cached === undefined ? {} : { since: cached.since }),
        ...(after === null ? {} : { after }),
      });
      const read = await ask(query);
      if (read === 'refused') {
        // A campaign the person can't see, or one that's gone, holds nothing for them.
        WORLDS.delete(key);
        return [];
      }
      if (read === null) return cached === undefined ? found : [...cached.byId.values()];
      found.push(...read.rows);
      after = read.next;
      if (after === null) break;
    }
    const merged = new Map(cached?.byId ?? []);
    for (const entity of found) merged.set(String(entity.id), entity);
    WORLDS.set(key, { since: askedAt, readAt: now, byId: merged });
    return [...merged.values()];
  };
  const byIds = async (ids: readonly string[]) => {
    if (ids.length === 0) return [];
    const read = await ask(new URLSearchParams({ ids: ids.join(',') }));
    return read === null || read === 'refused' ? [] : read.rows;
  };
  const documents = async (campaignId: string): Promise<WikiDocument[]> => {
    const answer = await fetch(
      `${origin}/api/v1/campaign_document?${new URLSearchParams({ campaign_id: campaignId }).toString()}`,
      { headers: cookie === null ? {} : { cookie }, signal: request.signal },
    ).catch(() => null);
    if (answer === null || !answer.ok) return [];
    const rows: unknown = Reflect.get(Object(await answer.json().catch(() => null)), 'campaign_documents');
    return Array.isArray(rows) ? (rows as WikiDocument[]) : [];
  };
  const matching = async (campaignId: string, text: string): Promise<CastEntity[]> => {
    const rows: unknown = Reflect.get(
      Object(
        await post(`/api/v1/campaign/${encodeURIComponent(campaignId)}/matching`, {
          matching: { text, limit: WORLD_LORE.matching_limit },
        }),
      ),
      'world_entities',
    );
    return Array.isArray(rows) ? (rows as CastEntity[]) : [];
  };
  const loreSearch = async (campaignId: string, text: string): Promise<{ name?: string; text?: string }[]> => {
    if (text.trim() === '') return [];
    const rows: unknown = Reflect.get(
      Object(
        await post(`/api/v1/campaign/${encodeURIComponent(campaignId)}/lore_search`, {
          lore_search: { text, k: WORLD_LORE.search_k, token_budget: WORLD_LORE.search_tokens },
        }),
      ),
      'passages',
    );
    return Array.isArray(rows) ? (rows as { name?: string; text?: string }[]) : [];
  };
  const framing = async (campaignId: string): Promise<CampaignFraming | null> => {
    const answer = await fetch(`${origin}/api/v1/campaign/${encodeURIComponent(campaignId)}/framing`, {
      headers: cookie === null ? {} : { cookie },
      signal: request.signal,
    }).catch(() => null);
    if (answer === null || !answer.ok) return null;
    const found: unknown = Reflect.get(Object(await answer.json().catch(() => null)), 'campaign_framing');
    return found !== null && typeof found === 'object' ? (found as CampaignFraming) : null;
  };
  const knownNames = async (campaignId: string): Promise<string[] | null> => {
    const answer = await fetch(`${origin}/api/v1/campaign/${encodeURIComponent(campaignId)}/known_names`, {
      headers: cookie === null ? {} : { cookie },
      signal: request.signal,
    }).catch(() => null);
    if (answer === null || !answer.ok) return null;
    const party: unknown = Reflect.get(
      Object(Reflect.get(Object(await answer.json().catch(() => null)), 'known_names')),
      'party',
    );
    // No PCs, no party to learn names: everyone is known (as the server's naming_for).
    return Array.isArray(party) && party.length > 0 ? party.map(String) : null;
  };
  const post = async (path: string, body: unknown): Promise<unknown> => {
    const answer = await fetch(`${origin}${path}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...(cookie === null ? {} : { cookie }) },
      body: JSON.stringify(body),
      signal: request.signal,
    }).catch(() => null);
    return answer === null || !answer.ok ? null : answer.json().catch(() => null);
  };
  const advanceClock = async (campaignId: string, minutes: number, reason: string): Promise<WikiClock | null> => {
    const clock: unknown = Reflect.get(
      Object(await post(`/api/v1/campaign/${encodeURIComponent(campaignId)}/clock`, { clock: { minutes, reason } })),
      'clock',
    );
    const day: unknown = Reflect.get(Object(clock), 'day');
    const time: unknown = Reflect.get(Object(clock), 'time');
    const total: unknown = Reflect.get(Object(clock), 'minutes');
    return typeof day === 'number' && typeof time === 'string' && typeof total === 'number'
      ? { minutes: total, day, time }
      : null;
  };
  const movePerson = async (personId: string, locationId: string, reason: string): Promise<boolean> =>
    (await post('/api/v1/person_move', {
      person_move: { person_id: personId, to_location_id: locationId, reason },
    })) !== null;
  const ensurePerson = async (
    campaignId: string,
    name: string,
    summary: string,
  ): Promise<{ id: string; name: string; created: boolean } | null> => {
    const person: unknown = Reflect.get(
      Object(await post(`/api/v1/campaign/${encodeURIComponent(campaignId)}/person`, { person: { name, summary } })),
      'person',
    );
    const id: unknown = Reflect.get(Object(person), 'id');
    if (typeof id !== 'string') return null;
    const named: unknown = Reflect.get(Object(person), 'name');
    return { id, name: typeof named === 'string' ? named : name, created: Reflect.get(Object(person), 'created') === true };
  };
  const cardPerson = async (card: Record<string, unknown>): Promise<{ person_id: string; campaign_id: string } | null> => {
    const made: unknown = await post('/api/v1/campaign/card_person', { card });
    const personId: unknown = Reflect.get(Object(made), 'person_id');
    const campaignId: unknown = Reflect.get(Object(made), 'campaign_id');
    return typeof personId === 'string' && typeof campaignId === 'string'
      ? { person_id: personId, campaign_id: campaignId }
      : null;
  };
  const sheet = async (personId: string): Promise<CharacterSheet | null> => {
    const answer: unknown = await post('/api/v1/dice/sheet', { sheet: { person_id: personId } });
    const read: unknown = Reflect.get(Object(answer), 'sheet');
    if (read === null || typeof read !== 'object') return null;
    const system: unknown = Reflect.get(read, 'system');
    const listed = (key: string): Record<string, unknown>[] => {
      const rows: unknown = Reflect.get(read, key);
      return Array.isArray(rows)
        ? rows.filter((row): row is Record<string, unknown> => row !== null && typeof row === 'object')
        : [];
    };
    return {
      system: typeof system === 'string' && system !== '' ? system : null,
      gear: listed('gear').map((item) => ({ name: String(item.name ?? '') })),
      abilities: listed('abilities').map((one) => ({ name: String(one.name ?? ''), kind: String(one.kind ?? '') })),
    };
  };
  return {
    sheet,
    campaign,
    byIds,
    documents,
    loreSearch,
    matching,
    framing,
    knownNames,
    advanceClock,
    movePerson,
    ensurePerson,
    cardPerson,
  };
}

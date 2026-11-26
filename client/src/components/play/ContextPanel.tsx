// SPDX-License-Identifier: AGPL-3.0-or-later
'use client';
/**
 * The play screen's context (the operator, 2026-11-21: "Any and all contextual information (combat
 * order, inventory, looting, characters, etc) belongs in the right popout context menu", with "The
 * sections of the right popout should be mutually exclusive accordions"). Who is here, where everyone
 * else was last seen, the sheet, and the dice; combat order, inventory and loot join as the VTT ships
 * them.
 */
import {
  AbilityScores,
  CampaignSeats,
  CharacterSheet,
  CombatOrder,
  CreationChoices,
  CurrentSceneTokens,
  DiceReplay,
  DiceTray,
  Inventory,
  Loot,
  SceneList,
} from '@zephyrex/vtt-play';
import { type ReactElement, useMemo, useState, useSyncExternalStore } from 'react';
import useSWR from 'swr';
import { useClient } from 'zephyrex';
import { Accordion, AccordionContent, AccordionItem, AccordionTrigger } from 'zephyrex/ui/accordion';
import { Button } from 'zephyrex/ui/button';
import { PersonVoice } from './PersonVoice';
import { useDrawer } from './CanonNotice';
import { RequestTimeline } from './RequestTimeline';
import { caption, type NamedPerson, shownName } from '~/features/chat/naming';
import { Avatar, AvatarFallback, AvatarImage } from 'zephyrex/ui/avatar';
import { inventoryLine, takenLine } from '~/features/play/seatActions';
import { type LucideIcon, Volume2 } from 'lucide-react';
import { type Presence, presentCast } from '~/features/chat/turnDecision';

export interface PanelMember {
  id: string;
  name: string;
  line: string;
  /** Their picture (the operator, 2026-11-26: "No pictures in the Here section needs fixing"). */
  picture?: string | null;
}

interface Entity {
  id: string;
  kind: string;
  name: string;
  location_id?: string | null;
  parent_id?: string | null;
  picture_url?: string | null;
}

/** Who is present, and where the rest were last placed, from the playthrough's records and the story. */
export function whereabouts(
  cast: readonly PanelMember[],
  seatId: string | null,
  entities: readonly Entity[],
  recent: Presence['recent'],
  /** The people with a token on the VTT's current scene: who is present, as the GM's turn reads it. */
  tokens: readonly string[] | null = null,
): { here: PanelMember[]; away: { member: PanelMember; place: string | null }[] } {
  const places = new Map(entities.filter((one) => one.kind === 'location').map((one) => [one.id, one]));
  const located = new Map(entities.filter((one) => one.kind === 'person').map((one) => [one.id, one.location_id ?? null]));
  const sceneLocation = seatId === null ? null : (located.get(seatId) ?? null);
  const presence: Presence = {
    tokens,
    vox: [],
    scene_location: sceneLocation,
    location_parents: Object.fromEntries([...places.values()].map((one) => [one.id, one.parent_id ?? null])),
    person_locations: Object.fromEntries(located),
    recent,
  };
  const { present } = presentCast(cast, presence);
  const here = cast.filter((member) => member.id === seatId || present.includes(member.id));
  const away = cast
    .filter((member) => !here.includes(member))
    .map((member) => ({ member, place: places.get(located.get(member.id) ?? '')?.name ?? null }));
  return { here, away };
}

/**
 * The RAW builder's ability scores (the VTT's rpg_builder), where the game system has methods for
 * them: 5e today. A system without them (DH2) shows nothing rather than an error.
 */
function BuilderStep({ personId }: { personId: string }): ReactElement | null {
  const client = useClient();
  const answers = (path: string, body: Parameters<typeof client.post>[1]) =>
    client.post(path, body).then(
      () => true,
      () => false,
    );
  // Each step shows only where the game system has it (5e today; DH2 answers 422).
  const choices = useSWR(['rpg-ai', 'builder-choices', personId], () =>
    answers('/v1/builder/choices', { choices: { person_id: personId } }),
  );
  const options = useSWR(['rpg-ai', 'builder-options', personId], () =>
    answers('/v1/builder/options', { options: { person_id: personId } }),
  );
  if (choices.data !== true && options.data !== true) return null;
  return (
    <div className='grid gap-4'>
      {choices.data === true && <CreationChoices personId={personId} />}
      {options.data === true && <AbilityScores personId={personId} />}
    </div>
  );
}

/** A person's initials, for a picture they don't have ("the hooded woman": "TH"). */
function initials(name: string): string {
  const words = name
    .trim()
    .split(/\s+/)
    .filter((word) => word !== '');
  return (words.length > 1 ? `${words[0]![0]}${words.at(-1)![0]}` : (words[0] ?? '?').slice(0, 2)).toUpperCase();
}

/** "Level 1 Human Cleric, Acolyte background (SRD 5.2.1)." as "Lv 1 Human Cleric"; another line, its first clause. */
export function shortLine(line: string): string {
  const text = line.trim();
  if (text === '') return '';
  const level = /^Level\s+(\d+)\s+([^,.(]+)/i.exec(text);
  if (level !== null) return `Lv ${level[1]} ${level[2]!.trim()}`;
  const first = text.split(/[,.;(]/)[0]!.trim();
  return first.length <= 32 ? first : '';
}

function Member({
  member,
  note,
  voiced = false,
}: {
  member: PanelMember;
  note?: string | null;
  /** A campaign's person: their voice can be picked here. */
  voiced?: boolean;
}): ReactElement {
  const [voicing, setVoicing] = useState(false);
  // The voice is picked in the bottom drawer, contextual to the button that opened it (the operator's layout
  // standard, 2026-11-26: "Bottom drawer is in lieu of popover menus"); inline only where there's no drawer.
  const drawer = useDrawer();
  // One line a person (the operator, 2026-11-26: "The right hand menu is very text-heavy"): the name, and what they
  // are in a few words ("Lv 1 Human Cleric"); the whole description stays in the record.
  const brief = shortLine(member.line);
  return (
    <li className='px-1 py-0.5'>
      <div className='flex min-h-9 items-center justify-between gap-2'>
        <Avatar className='size-8 shrink-0'>
          {member.picture ? <AvatarImage src={member.picture} alt='' /> : null}
          <AvatarFallback className='text-xs'>{initials(member.name)}</AvatarFallback>
        </Avatar>
        <span className='min-w-0 flex-1 truncate text-sm' title={member.line || undefined}>
          <span className='font-medium'>{member.name}</span>
          {brief !== '' && <span className='text-muted-foreground'> · {brief}</span>}
          {note ? <span className='text-muted-foreground'> · {note}</span> : null}
        </span>
        {voiced && (
          <Button
            type='button'
            variant='ghost'
            size='icon'
            className='size-9 shrink-0'
            aria-label={`${member.name}'s voice`}
            aria-expanded={drawer === null ? voicing : undefined}
            aria-haspopup={drawer === null ? undefined : 'dialog'}
            onClick={() =>
              drawer !== null
                ? drawer.open(<PersonVoice personId={member.id} />, `${member.name}'s voice`)
                : setVoicing((now) => !now)
            }
          >
            <Volume2 aria-hidden className='size-4' />
          </Button>
        )}
      </div>
      {voicing && <PersonVoice personId={member.id} />}
    </li>
  );
}

export interface ContextPanelProps {
  campaignId: string | null;
  cast: readonly PanelMember[];
  seatId: string | null;
  recent: Presence['recent'];
  /** The latest decided roll, as the VTT answered it: its dice tumble again here. */
  lastRoll?: unknown;
  /** How each person is shown to the party (features/chat/naming.ts): by description until their name is learned. */
  naming?: readonly NamedPerson[];
  /** What the seat did in the panel (took, dropped, gave, used), as its action line in the chat, as if typed (the
   * operator, 2026-11-26); targetId names the person given to. */
  onAct?: (line: string, targetId: string | null) => void;
  /** The GM's seat: the combat order shows always (the GM starts fights there); a player sees it in a fight. */
  gm?: boolean;
}

/**
 * The open chat's context, handed to the app wrapper's right-hand sidebar (the framework's
 * SidebarContext, a pop-out from the right as the navigation is from the left). The chat writes its
 * props here; the sidebar, outside the chat's tree, reads them.
 */
let current: ContextPanelProps | null = null;
const listeners = new Set<() => void>();
export function setContextPanel(next: ContextPanelProps | null): void {
  current = next;
  for (const listener of listeners) listener();
}
function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/** One of the chat's actions (what the ⋯ menu held), shown in the sidebar. */
export interface ChatAction {
  label: string;
  icon: LucideIcon;
  run: () => void;
  disabled?: boolean;
}
export interface ActionGroup {
  label: string;
  actions: readonly ChatAction[];
}

let actions: readonly ActionGroup[] | null = null;
const actionListeners = new Set<() => void>();
/** The open chat's actions, published each render (their handlers read the chat's latest state). */
export function setContextActions(next: readonly ActionGroup[] | null): void {
  actions = next;
  for (const listener of actionListeners) listener();
}
function subscribeActions(listener: () => void): () => void {
  actionListeners.add(listener);
  return () => actionListeners.delete(listener);
}

/** The chat's actions as a list in the sidebar (the operator, 2026-11-22: the ⋯ menu moves here). */
function ChatActions(): ReactElement | null {
  const groups = useSyncExternalStore(
    subscribeActions,
    () => actions,
    () => null,
  );
  if (groups === null) return null;
  return (
    <div className='grid gap-3'>
      {groups.map((group) => (
        <section key={group.label} aria-label={group.label} className='grid gap-1'>
          <h3 className='px-1 text-xs font-semibold uppercase tracking-wide text-muted-foreground'>{group.label}</h3>
          {group.actions.map(({ label, icon: Icon, run, disabled }) => (
            <Button
              key={label}
              type='button'
              variant='ghost'
              className='h-11 justify-start gap-2'
              disabled={disabled}
              onClick={run}
            >
              <Icon className='size-4' aria-hidden /> {label}
            </Button>
          ))}
        </section>
      ))}
    </div>
  );
}

/** What the right-hand sidebar shows while a chat is open. */
export function ContextSidebar(): ReactElement | null {
  const props = useSyncExternalStore(
    subscribe,
    () => current,
    () => null,
  );
  return props === null ? null : <ContextPanel {...props} />;
}

export function ContextPanel({
  campaignId,
  cast,
  seatId,
  recent,
  lastRoll = null,
  onAct,
  gm = false,
  naming = [],
}: ContextPanelProps): ReactElement {
  const client = useClient();
  const entities = useSWR(campaignId !== null ? ['rpg-ai', 'panel-entities', campaignId] : null, async () => {
    const page = await client.get('/v1/world_entity', { campaign_id: campaignId ?? '', limit: '200' });
    const rows = Reflect.get(Object(page), 'world_entities');
    return Array.isArray(rows) ? (rows as Entity[]) : [];
  });
  // Who is here is who has a token on the VTT's current scene (the operator, 2026-11-23: "Tracking who is in
  // the scene is completely broken"; the server's turns read the same), else the story's reading. The key
  // names the scene's tokens, so the map step's refresh reads it again.
  const sceneTokens = useSWR(
    campaignId !== null ? `rpg-ai:scene-tokens:${campaignId}` : null,
    async () => {
      const answer = await client.post('/v1/scene/current', { current: { campaign_id: campaignId ?? '' } });
      const found = Reflect.get(Object(answer), 'scene') ?? Reflect.get(Object(answer), 'current') ?? answer;
      const sceneId = Reflect.get(Object(found), 'id');
      if (typeof sceneId !== 'string') return null;
      // The scene's own read (membership checked), which sees every token: a character moved between scenes
      // has a token the system made, which a list of one's own rows misses (VTT, 2026-11-23).
      const page = await client.get(`/v1/scene/${sceneId}/tokens`);
      const rows = Reflect.get(Object(page), 'scene_tokens');
      return (Array.isArray(rows) ? rows : []).flatMap((row) => {
        // The scene's read names the wiki person entity_id.
        const person = Reflect.get(Object(row), 'entity_id') ?? Reflect.get(Object(row), 'person_id');
        return typeof person === 'string' ? [person] : [];
      });
    },
    { shouldRetryOnError: false },
  );
  const tokens =
    sceneTokens.data !== undefined && sceneTokens.data !== null && sceneTokens.data.length > 0 ? sceneTokens.data : null;
  // Anyone with a token on the scene is here, the campaign's NPCs too, not only the chat's cast.
  const people = useMemo(() => {
    const known = new Set(cast.map((member) => member.id));
    const onScene = (entities.data ?? []).filter(
      (one) => one.kind === 'person' && !known.has(one.id) && (tokens ?? []).includes(one.id),
    );
    const shown = (member: PanelMember): PanelMember => ({ ...member, name: caption(shownName(member.name, naming)) });
    return [
      ...cast,
      ...onScene.map((one) => ({ id: one.id, name: one.name, line: '', picture: one.picture_url ?? null })),
    ].map(shown);
  }, [cast, entities.data, tokens, naming]);
  const { here, away } = useMemo(
    () => whereabouts(people, seatId, entities.data ?? [], recent, tokens),
    [people, seatId, entities.data, recent, tokens],
  );
  const sheetFor = seatId ?? cast[0]?.id ?? null;
  // Whether a fight is on (the VTT's current encounter): the panel holds only what the moment needs.
  const encounter = useSWR(
    campaignId !== null ? ['rpg-ai', 'panel-encounter', campaignId] : null,
    async () =>
      Reflect.get(
        Object(await client.post('/v1/encounter/current', { current: { campaign_id: campaignId ?? '' } })),
        'encounter',
      ) ?? null,
    { refreshInterval: 10_000 },
  );
  const fighting = encounter.data !== undefined && encounter.data !== null;
  return (
    <div className='grid gap-2'>
      <div className='px-2'>
        <Accordion type='single' defaultValue='here'>
          <AccordionItem value='chat'>
            <AccordionTrigger>This chat</AccordionTrigger>
            <AccordionContent>
              <ChatActions />
            </AccordionContent>
          </AccordionItem>
          <AccordionItem value='here'>
            <AccordionTrigger>Here ({here.length})</AccordionTrigger>
            <AccordionContent>
              <ul aria-label='Here' className='grid'>
                {here.map((member) => (
                  <Member key={member.id} member={member} voiced={campaignId !== null} />
                ))}
              </ul>
            </AccordionContent>
          </AccordionItem>
          {away.length > 0 && (
            <AccordionItem value='away'>
              <AccordionTrigger>Elsewhere ({away.length})</AccordionTrigger>
              <AccordionContent>
                <ul aria-label='Elsewhere' className='grid'>
                  {away.map(({ member, place }) => (
                    <Member key={member.id} member={member} note={place ?? 'unknown'} voiced={campaignId !== null} />
                  ))}
                </ul>
              </AccordionContent>
            </AccordionItem>
          )}
          {campaignId !== null && (gm || fighting) && (
            // The fight in progress (the VTT's rpg_combat): its round, the initiative order, whose
            // turn it is; the GM rolls, starts, advances and ends it here.
            <AccordionItem value='combat'>
              <AccordionTrigger>Combat order</AccordionTrigger>
              <AccordionContent>
                <CombatOrder campaignId={campaignId} />
              </AccordionContent>
            </AccordionItem>
          )}
          {campaignId !== null && (
            // The table (the operator, 2026-11-21: tables belong in the play area): the campaign's
            // scenes (the GM makes one current), its seats, and what's on the current map.
            <AccordionItem value='table'>
              <AccordionTrigger>Table</AccordionTrigger>
              <AccordionContent>
                <div className='grid gap-4'>
                  <SceneList campaignId={campaignId} />
                  <CampaignSeats campaignId={campaignId} />
                  <CurrentSceneTokens campaignId={campaignId} />
                </div>
              </AccordionContent>
            </AccordionItem>
          )}
          {sheetFor !== null && (
            <AccordionItem value='sheet'>
              <AccordionTrigger>Character sheet</AccordionTrigger>
              <AccordionContent>
                <div className='grid gap-4'>
                  <BuilderStep personId={sheetFor} />
                  <CharacterSheet personId={sheetFor} />
                </div>
              </AccordionContent>
            </AccordionItem>
          )}
          {sheetFor !== null && (
            <AccordionItem value='inventory'>
              <AccordionTrigger>Inventory</AccordionTrigger>
              <AccordionContent>
                <Inventory
                  personId={sheetFor}
                  onAction={
                    sheetFor === seatId && onAct
                      ? (action) => onAct(inventoryLine(action), action.to?.personId ?? null)
                      : undefined
                  }
                />
              </AccordionContent>
            </AccordionItem>
          )}
          {sheetFor !== null && (
            // What lies where the character is (the operator: looting belongs in the context panel).
            <AccordionItem value='loot'>
              <AccordionTrigger>Loot here</AccordionTrigger>
              <AccordionContent>
                <Loot
                  personId={sheetFor}
                  onTaken={sheetFor === seatId && onAct ? (item) => onAct(takenLine(item), null) : undefined}
                />
              </AccordionContent>
            </AccordionItem>
          )}
          {sheetFor !== null && (
            <AccordionItem value='dice'>
              <AccordionTrigger>Dice</AccordionTrigger>
              <AccordionContent>
                <div className='grid gap-4'>
                  {lastRoll !== null && (
                    // The latest decided roll, replayed (the operator: "The dice tray / animation could
                    // also be in the right popout").
                    <DiceReplay result={lastRoll} />
                  )}
                  <DiceTray personId={sheetFor} />
                </div>
              </AccordionContent>
            </AccordionItem>
          )}
          {/* Each request's dispatch and answer, in ms, for debugging (the operator, 2026-11-26): last, folded. */}
          <AccordionItem value='requests'>
            <AccordionTrigger>Request timings</AccordionTrigger>
            <AccordionContent>
              <RequestTimeline />
            </AccordionContent>
          </AccordionItem>
        </Accordion>
      </div>
    </div>
  );
}

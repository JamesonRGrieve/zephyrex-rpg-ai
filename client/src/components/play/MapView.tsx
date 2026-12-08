// SPDX-License-Identifier: AGPL-3.0-or-later
'use client';
/**
 * The campaign's map (the operator, 2026-11-21: "Quick swap between chat and map"): the VTT's view of
 * the campaign's current scene, as the person may see it. A campaign with no scene says so.
 */
import {
  type ContextAction,
  SceneCanvas,
  SceneList,
  type SceneTarget,
  ScopeMap,
  useSceneView,
  type ViewToken,
} from '@zephyrex/vtt-play';
import { type NamedPerson, caption, shownName } from '~/features/chat/naming';
import { mapChoices } from '~/features/play/seatActions';
import { asSeat, seatTokenId, withoutTokens } from '~/features/play/seatView';
import { LoadProblem } from 'zephyrex/ui/load-problem';
import { useId, useState } from 'react';
import type { ReactElement } from 'react';
import useSWR, { useSWRConfig } from 'swr';
import { useClient } from 'zephyrex';
import { SkeletonRows } from 'zephyrex/ui/skeleton';
import { Button } from 'zephyrex/ui/button';

export function MapView({
  campaignId,
  gm = false,
  onOpenRecord,
  seatPersonId = null,
  onAct,
  naming = [],
}: {
  campaignId: string | null;
  /** Who the party knows by name (features/chat/naming): a token of someone unknown is shown by their description. */
  naming?: readonly NamedPerson[];
  personHref?: (id: string) => string | null;
  /** A person named in the area view: their record, in the drawer, as the seat may see it. */
  onOpenRecord?: (personId: string) => void;
  /**
   * The GM's seat: the campaign's scenes, to make one current (the operator, 2026-11-22: "Is full map
   * functionality with GM and player control in as well?"). Placing, fog and measuring follow from the VTT.
   */
  gm?: boolean;
  /** The person the seat plays: what the map's right-click (or long-press) menu offers them. */
  seatPersonId?: string | null;
  /** A menu choice, as the seat's action line in the chat (the operator, 2026-11-26: "Right click interact in the
   * vtt should trigger action lines in the chat as if typed"); targetId names the person acted on. */
  onAct?: (line: string, targetId: string | null) => void;
}): ReactElement {
  // The scene's map, or the area around it (the operator, 2026-11-24: "a scope-out mode that shows, for example,
  // the town instead of the house, with a group token for each group of notable NPCs if multiple occupy the same
  // building"): the VTT's scopes, a group token per building.
  const [view, setView] = useState<'scene' | 'area'>('scene');
  const client = useClient();
  // The GM's Make current (in the VTT's scene list) shows here within seconds.
  const scene = useSWR(
    campaignId === null ? null : ['rpg-ai', 'current-scene', campaignId],
    async () => {
      const answer = await client.post('/v1/scene/current', { current: { campaign_id: campaignId ?? '' } });
      const found = Reflect.get(Object(answer), 'scene') ?? Reflect.get(Object(answer), 'current') ?? answer;
      const id = Reflect.get(Object(found), 'id');
      return typeof id === 'string' ? id : null;
    },
    gm ? { refreshInterval: 5000 } : undefined,
  );
  if (campaignId === null) return <p className='p-4 text-sm text-muted-foreground'>This chat has no campaign map.</p>;
  const views = (
    <div role='radiogroup' aria-label='Map view' className='flex gap-1 rounded-lg border p-1 text-sm'>
      {(['scene', 'area'] as const).map((one) => (
        <button
          key={one}
          type='button'
          role='radio'
          aria-checked={view === one}
          onClick={() => setView(one)}
          className={
            view === one ? 'flex-1 rounded-md bg-primary/10 px-3 py-1.5 font-medium' : 'flex-1 rounded-md px-3 py-1.5'
          }
        >
          {one === 'scene' ? 'Scene' : 'Area'}
        </button>
      ))}
    </div>
  );
  if (view === 'area')
    return (
      <div className='mx-auto grid w-full max-w-5xl flex-1 content-start gap-3 px-3 pt-3 pb-4'>
        {views}
        <ScopeMap
          campaignId={campaignId}
          asPlayer={!gm}
          onOpenRecord={(personId) => onOpenRecord?.(personId)}
          onOpenScene={() => setView('scene')}
        />
      </div>
    );
  if (scene.data === undefined && scene.error === undefined) return <SkeletonRows rows={3} />;
  const scenes = gm ? (
    <details className='rounded-lg border px-3 py-2'>
      <summary className='cursor-pointer text-sm font-medium'>Scenes</summary>
      <div className='pt-2'>
        <SceneList campaignId={campaignId} />
      </div>
    </details>
  ) : null;
  if (scene.error !== undefined || scene.data === null)
    return (
      <div className='mx-auto grid w-full max-w-5xl gap-3 px-3 pt-3 pb-4'>
        {views}
        <p className='text-sm text-muted-foreground'>
          {gm ? 'No scene is current. Make one current below.' : 'No map yet: the GM hasn’t set a scene.'}
        </p>
        {scenes}
      </div>
    );
  return (
    <div className='mx-auto flex min-h-0 w-full max-w-5xl flex-1 flex-col gap-3 px-3 pt-3 pb-4'>
      {views}
      {scenes}
      <PlayScene
        sceneId={scene.data ?? ''}
        campaignId={campaignId}
        gm={gm}
        seatPersonId={seatPersonId}
        onAct={onAct}
        naming={naming}
      />
    </div>
  );
}

/**
 * The scene as the play screen shows it: the map alone, touched and dragged directly (the operator,
 * 2026-11-22, of the token list's arrow buttons: "What the fuck are those arrow keys? Just click or tap to
 * interact"). The VTT's own pages keep their token list.
 */
function PlayScene({
  sceneId,
  campaignId,
  gm,
  seatPersonId,
  onAct,
  naming,
}: {
  sceneId: string;
  campaignId: string;
  gm: boolean;
  seatPersonId: string | null;
  onAct?: (line: string, targetId: string | null) => void;
  naming: readonly NamedPerson[];
}): ReactElement {
  const client = useClient();
  // A player's seat sees through its own token (features/play/seatView): found on the first read, then asked for.
  const [seat, setSeat] = useState<{ scene: string; token: string } | null>(null);
  const scene = useSceneView(sceneId, gm || seat?.scene !== sceneId ? undefined : seat.token, { asPlayer: !gm });
  const [announcement, setAnnouncement] = useState('');
  const { data: loaded } = scene;
  const found = !gm && loaded.state === 'ready' ? seatTokenId(loaded.view, seatPersonId) : undefined;
  // Kept as the render reads it (React's adjusting state while rendering), never from an effect.
  if (found !== undefined && (seat?.scene !== sceneId || seat.token !== found)) setSeat({ scene: sceneId, token: found });
  if (loaded.state === 'loading') return <SkeletonRows rows={4} />;
  if (loaded.state === 'failed') return <LoadProblem what='the map' error={loaded.error} onRetry={scene.retry} />;
  const seen = gm ? loaded.view : found === undefined ? withoutTokens(loaded.view) : asSeat(loaded.view);
  // The tokens as the party knows them (the operator, 2026-12-04: "Map also leaks character names"): a person no PC
  // has learned the name of is labelled by their description. The GM sees every name.
  const data = gm
    ? loaded
    : {
        ...loaded,
        view: {
          ...seen,
          tokens: seen.tokens.map((one) => (one.name ? { ...one, name: caption(shownName(one.name, naming)) } : one)),
        },
      };
  const move = (one: ViewToken, x: number, y: number): void => {
    void scene.move(one, x, y);
    setAnnouncement(`${one.name ?? 'Token'} moved`);
  };
  // The menu's choices for what was right-clicked: each writes the seat's action line, as if typed; a pick-up takes
  // the item first (the same write as the panel's Loot), so the line follows only what happened.
  const contextActions = (target: SceneTarget): ContextAction[] =>
    onAct === undefined
      ? []
      : mapChoices(target, seatPersonId).map((choice) => ({
          label: choice.label,
          run: () => {
            void (async () => {
              if (choice.pickUp && target.id !== undefined && seatPersonId !== null) {
                try {
                  const path = `/v1/item_instance/${target.id}`;
                  const current = (await client.get(path)) as { item_instance?: unknown };
                  await client.put(
                    path,
                    { item_instance: { owner_person_id: seatPersonId, location_id: null } },
                    current.item_instance ?? current,
                  );
                } catch (error) {
                  setAnnouncement(`Couldn't pick up ${target.name ?? 'that'}: ${String(error)}`);
                  return;
                }
                scene.retry();
              }
              onAct(choice.line, target.kind === 'token' ? (target.personId ?? null) : null);
              setAnnouncement(choice.label);
            })();
          },
        }));
  return (
    // The map takes the height the screen leaves it (the operator, 2026-11-24, of a map using a third of the
    // phone: VTT's fill opens it filled by its width or height, whichever fills more; pinch and pan as before).
    <section aria-label={data.view.name ?? 'Map'} className='flex min-h-[60svh] flex-1 flex-col gap-2'>
      <SceneCanvas view={data.view} onMove={move} onContextAction={contextActions} fill />
      {scene.problem !== null && (
        <p role='alert' className='text-sm text-destructive'>
          {scene.problem}
        </p>
      )}
      <p aria-live='polite' className='sr-only'>
        {announcement}
      </p>
      {gm && (
        <MoveToScene
          tokens={data.view.tokens}
          sceneId={sceneId}
          campaignId={campaignId}
          onMoved={(name) => {
            setAnnouncement(`${name} moved to another scene`);
            scene.retry();
          }}
        />
      )}
    </section>
  );
}

/**
 * The GM moves someone to another scene (the operator, 2026-11-23: "The DM needs the ability to … move
 * them in a scene and between scenes"): the VTT takes the token off this scene and onto the target at its
 * entry (POST /v1/scene_token/{id}/move_scene), and where the story says they are follows.
 */
function MoveToScene({
  tokens,
  sceneId,
  campaignId,
  onMoved,
}: {
  tokens: readonly ViewToken[];
  sceneId: string;
  campaignId: string;
  onMoved: (name: string) => void;
}): ReactElement | null {
  const client = useClient();
  const { mutate } = useSWRConfig();
  const ids = { who: useId(), where: useId() };
  const scenes = useSWR(['rpg-ai', 'campaign-scenes', campaignId], async () => {
    const answer = await client.get('/v1/scene', { campaign_id: campaignId });
    const rows = Reflect.get(Object(answer), 'scenes');
    return (Array.isArray(rows) ? rows : []).flatMap((row) => {
      const id = Reflect.get(Object(row), 'id');
      const name = Reflect.get(Object(row), 'name');
      return typeof id === 'string' && id !== sceneId
        ? [{ id, name: typeof name === 'string' ? name : 'Untitled scene' }]
        : [];
    });
  });
  const [who, setWho] = useState('');
  const [where, setWhere] = useState('');
  const [problem, setProblem] = useState<string | null>(null);
  const others = scenes.data ?? [];
  if (tokens.length === 0 || others.length === 0) return null;
  const move = async () => {
    const token = tokens.find((one) => one.id === who);
    if (token === undefined || where === '') return;
    try {
      await client.post(`/v1/scene_token/${token.id}/move_scene`, { move_scene: { scene_id: where } });
      setProblem(null);
      setWho('');
      onMoved(token.name ?? 'Token');
      // Who is here follows the tokens: the Context panel and the cast read them again.
      void mutate((key) => JSON.stringify(key ?? '').match(/scene|token|person|world_entity/) !== null);
    } catch (error) {
      setProblem(error instanceof Error ? error.message : 'They could not be moved.');
    }
  };
  return (
    <form
      aria-label='Move to another scene'
      className='flex flex-wrap items-end gap-2 rounded-lg border px-3 py-2'
      onSubmit={(event) => {
        event.preventDefault();
        void move();
      }}
    >
      <div className='grid gap-1'>
        <label htmlFor={ids.who} className='text-xs font-medium'>
          Move
        </label>
        <select
          id={ids.who}
          className='h-11 rounded-md border bg-background px-2 text-sm'
          value={who}
          onChange={(event) => setWho(event.target.value)}
        >
          <option value=''>Someone here</option>
          {tokens.map((one) => (
            <option key={one.id} value={one.id}>
              {one.name ?? 'Token'}
            </option>
          ))}
        </select>
      </div>
      <div className='grid gap-1'>
        <label htmlFor={ids.where} className='text-xs font-medium'>
          To
        </label>
        <select
          id={ids.where}
          className='h-11 rounded-md border bg-background px-2 text-sm'
          value={where}
          onChange={(event) => setWhere(event.target.value)}
        >
          <option value=''>A scene</option>
          {others.map((one) => (
            <option key={one.id} value={one.id}>
              {one.name}
            </option>
          ))}
        </select>
      </div>
      <Button type='submit' variant='outline' className='h-11' disabled={who === '' || where === ''}>
        Move
      </Button>
      {problem !== null && (
        <p role='alert' className='w-full text-sm text-destructive'>
          {problem}
        </p>
      )}
    </form>
  );
}

// SPDX-License-Identifier: AGPL-3.0-or-later
'use client';
/**
 * The play surface: one chat's branch as a column of turns, the reply being written as it streams,
 * and the composer pinned to the bottom. Out-of-character table talk is sent and kept like any
 * message but never asks for a reply and never reaches the model (docs/DESIGN.md).
 *
 * The chat is a tree: sending adds a child of the message shown last; a reply's alternatives are
 * swipes of one message; "Branch from here" makes the next message a new fork.
 */
import { useHidden } from 'zephyrex/hooks/useWrites';
import {
  BookOpen,
  Clock3,
  Map as MapIcon,
  MessagesSquare,
  PanelRight,
  Download,
  Flag,
  GitFork,
  LoaderCircle,
  Image as ImageIcon,
  Pause,
  Play,
  ScanText,
  Settings2,
  RotateCw,
  Square,
} from 'lucide-react';
import { useRouter, useSearchParams } from 'next/navigation';
import { type ReactElement, useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore } from 'react';
import { deferWithUndo, notify } from 'zephyrex/hooks/useToast';
import { Badge } from 'zephyrex/ui/badge';
import { Button } from 'zephyrex/ui/button';
import { LoadProblem } from 'zephyrex/ui/load-problem';
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from 'zephyrex/ui/sheet';
import { useIsMobile } from 'zephyrex/hooks/useMobile';
import { SkeletonRows } from 'zephyrex/ui/skeleton';
import { useWakeLock } from '~/features/browser/useWakeLock';
import { activeLeaf, branchTo, latestLeaf, nextParent, treeRows } from '~/features/chat/branch';
import type { ComposerChannel } from '~/features/chat/outgoing';
import { GM_TURN, roundTurns } from '~/features/chat/seat';
import { withoutSpeakerPrefix } from '~/features/chat/speakerPrefix';
import { stillHolds } from '~/features/chat/streamHold';
import { nextSpeaker, siblingsOf, talkativenessOf } from '~/features/chat/turns';
import {
  deviceLanguage,
  expressionFor,
  moveMessageUp,
  drawPicture,
  pictureOfScene,
  searchWeb,
  type InspectedPrompt,
  inspectPrompt,
  summarizeBranch,
  checkCanon,
  translateText,
  genText,
  cutMessages,
  decideNextTurn,
} from '~/features/chat/inspectPrompt';
import { speakingStore, useSpeaking } from '~/features/speech/speaking';
import { ScriptPrompt } from './ScriptPrompt';
import { TalkingSprite } from './TalkingSprite';
import { illustrationPoints, type StoryLine, storyEpub, storyLines } from '~/features/export/epub';
import { runScript } from '~/features/chat/stscript';
import { toggled } from '~/features/chat/hide';
import { cutIndexes, deleteCount, messagesText } from '~/features/chat/scriptMessages';
import { sameVariables } from '~/features/chat/variables';
import { chatToJsonl, chatToText } from '~/features/import/stChat';
import { applyRegex, type RegexPlacement } from '~/features/chat/regex';
import { foldersOf } from '~/features/chat/library';
import { type Command, COMMAND_HELP, parseCommand } from '~/features/chat/commands';
import { type CharacterVoice, speak, speechSupport, stopSpeaking, voiceFrom, voiceOf } from '~/features/speech/voice';
import { listenOnce } from '~/features/speech/screenless';
import { timeStep } from '~/features/debug/requestTimeline';
import { useScreenless } from '~/features/speech/useScreenless';
import { readLines } from './StructuredLines';
import { structuredVoiceParts, voiceParts } from '~/features/speech/voiceActing';
import {
  hasVoiceModel,
  prefetchSpeech,
  type SpeechStyle,
  speakOnServer,
  stopServerSpeech,
} from '~/features/speech/serverVoice';
import { DEFAULT_USER_NAME, splitReasoning } from '~/features/prompt/assemble';
import { expandMacros } from '~/features/prompt/macros';
import { useReply } from '~/features/chat/useReply';
import type { SavedLine } from '~/features/chat/replyStream';
import { useDeviceSettings } from '~/features/settings/useDeviceSettings';
import type { TextSize } from '~/features/settings/deviceSettings';
import { cn } from '~/lib/utils';
import { INSPIRATION, isSearchApi, LIMITS, PICTURE, TABLE } from '~/contract';
import { hasNote, type ProposedNote, proposedNote } from '~/features/chat/proposedNote';
import { type ReplyStats, replyStats, timed } from '~/features/chat/replyStats';
import {
  type Character,
  type Chat,
  type ChatMessage,
  chats,
  endpoints,
  lorebookEntries,
  lorebooks,
  messages,
  type Persona,
  personas,
  presets,
  quickReplies,
  regexScripts,
  campaigns,
  scenarios,
  characterExpressions,
  idOf,
  chatSchema,
  connectionProfiles,
} from '~/features/data/records';
import { ChatSettings, type LoreSettingsValue } from './ChatSettings';
import { formatLines, fromVoice, type VoicedItem } from './LineQueue';
import { Composer } from './Composer';
import { ScenarioPlay } from '~/components/campaign/ScenarioPlay';
import { BranchTree } from './BranchTree';
import { ContextInspector } from './ContextInspector';
import { NextSpeaker } from './NextSpeaker';
import { NamesWithoutLore } from '~/components/lore/NamesWithoutLore';
import { namesWithoutLore } from '~/features/lore/namesWithoutLore';
import { useClient, writeProblem } from 'zephyrex';
import { sessionName } from '~/features/data/playRecords';
import { useCampaign } from './useCampaign';
import { useEndSession } from './useEndSession';
import type { CanonNoticeValue } from './CanonNotice';
import { PARTY_TAG, useCast } from '~/features/data/cast';
import { CanonOff, useDrawer } from './CanonNotice';
import { StoryFlag, type StoryFlagValue } from './StoryFlag';
import { RecordPage } from '@zephyrex-rpg/wiki/pages/RecordPage';
import { RollSheet } from './RollSheet';
import type { NarratorStyle } from '~/features/models/narratorStyle';
import { SheetPanel } from './SheetPanel';
import { type ActionGroup, type ChatAction, ContextSidebar, setContextActions, setContextPanel } from './ContextPanel';
import { SidebarContent } from 'zephyrex/components/appwrapper/src/SidebarContentManager';
import { useSidebar } from 'zephyrex/ui/sidebar';

/** One part of a reply as it streams: under its speaker when known. */
type StreamPart = { speaker_id: string | null; text: string; name?: string };

/** A page of a chat's rows (the framework's largest; a list answers 100 when not told). */
const ROW_PAGE = 1000;

/** Every row of a chat's list, page by page, so none drops off once a busy chat makes hundreds. */
async function everyRow(
  client: { get: (path: string, query: Record<string, string>) => Promise<unknown> },
  path: string,
  key: string,
  chatId: string,
): Promise<unknown[]> {
  const all: unknown[] = [];
  for (let offset = 0; ; offset += ROW_PAGE) {
    const page = await client.get(path, { chat_id: chatId, limit: String(ROW_PAGE), offset: String(offset) });
    const rows = Reflect.get(Object(page), key);
    const got: unknown[] = Array.isArray(rows) ? rows : [];
    all.push(...got);
    if (got.length < ROW_PAGE) return all;
  }
}
/** One element for the right-hand sidebar, so its content is set once, not on every render. */
const CONTEXT_SIDEBAR = <ContextSidebar />;
import { MapView } from './MapView';
import { checkInspiration, inspirationOf, spendInspiration } from '~/features/chat/inspiration';
import { rollStakes, stakesLine, statedOutcomes, testThreshold, withOutcome } from '~/features/chat/rollStakes';
import { decideRoll, makeRoll, type NeededRoll, testLine } from '~/features/chat/rollStep';
import { carryFromLine, storyCheck, storyNote } from '~/features/chat/storyCheck';
import { type OutputFlag, merged, seatSpans, withFlag } from '~/features/chat/outputFlags';
import { completeText, metaBreak, narrateSegments, replayOf } from '~/features/chat/voiceGuard';
import { oneLine } from '~/features/prompt/party';
import { inventedRolls } from '~/lib/mechanics';
import { actedParts } from '~/features/chat/actionLines';
import { asksSeat } from '~/features/chat/askedOfSeat';
import { caption, describedPeople, shownName } from '~/features/chat/naming';
import { useAppendChain } from '~/features/chat/useAppendChain';
import {
  aimAt,
  clarify,
  ensurePerson,
  mapStep,
  placeParty,
  refreshStatusLine,
  rewindPlace,
  worldTick,
} from '~/features/chat/mapStep';
import { type AuthoringStep, authorNpc, npcNeeded } from '~/features/chat/authorNpc';
import { fetchSpeechOptions } from '~/features/chat/speechOptions';
import { namesIn } from '~/features/chat/namesIn';
import { labelLines, readLabels } from '~/features/chat/labelLines';
import { newestRows } from '~/features/chat/decisionRows';
import type { Revision } from './RevisionButton';
import useSWR from 'swr';
import { mutate as globalMutate } from 'swr';
import { createPortal } from 'react-dom';
import { APP_BAR_ACTIONS } from '~/components/common/AppPage';
import { SeatSwitch } from './SeatPicker';
import { type DecisionCall, readDecisionCall } from './DecisionCalls';
import { narrationParts, partFlags, saveParts } from '~/lib/saveTurn';
import {
  aiTurn,
  asksCheck,
  type AttackStakes,
  attackStakesLine,
  type Combatant,
  combatCheck,
  combatLine,
  unresolvedLine,
  waitingLine,
  combatTurn,
  currentEncounter,
  fightRefusal,
  gmRuns,
  nextTurn,
  strikeOptions,
} from '~/features/chat/combat';
import { EntityLinksProvider, linkableEntities } from './EntityLinks';
import type { Viewer } from '@zephyrex-rpg/wiki/features/viewer';
import { useSceneBackground } from './useSceneBackground';
import { useAutoReply } from './useAutoReply';
import type { GroupSettings } from '~/features/chat/groupSettings';
import { type Injection, injectionsText, withInjection, withoutInjection } from '~/features/chat/injections';
import { Recap } from './Recap';
import { MessageItem, type MessageView } from './MessageItem';

/** The chat's text size on this device (A49). */
const TEXT_SIZE_CLASS: Record<TextSize, string> = {
  small: 'text-sm',
  normal: 'text-base',
  large: 'text-lg',
  larger: 'text-xl',
};
/** The campaign's resolution mode (A63–A66), named in the header. */
const MODE_LABELS = { narrative: 'Narrative', mechanical: 'Rules as written', hybrid: 'Hybrid' } as const;
const MODE_HINTS = {
  narrative: 'the story decides; rolls only at real stakes',
  mechanical: 'the rules decide every action they cover',
  hybrid: 'rules for some scenes, story for others',
} as const;
const NARRATOR = 'Narrator';
/** The most faces the top bar shows before "+n". */
const MAX_FACES = 4;
/** The pending turn is the narrator's (A20), not a character's. */
const NARRATOR_TURN = 'narrator';
/**
 * Schema-constrained turns (docs/DESIGN.md, Structured lines). Off for now (the hand-piloted run,
 * 2026-11-22): on prod the narrator echoed the person's line and a turn hit the proxy's 504 before its
 * first byte. The text path and its splitter run meanwhile; on again once the server streams items
 * as they decode.
 */
const STRUCTURED_TURNS = false;
/** The app bar's slot is there from the first render: nothing to listen for. */
const noSubscription = () => () => undefined;
const YOU = 'You';
/** The chat commands a script may run (the rest are STscript's own). */
const SCRIPT_ACTIONS: ReadonlySet<string> = new Set([
  'sys',
  // Audit gap 5: the chat's model asked for text a script pipes on, or keeps as a system line.
  'gen',
  'genraw',
  'sysgen',
  'comment',
  // Audit gap 5: the chat's injections, kept until flushed.
  'inject',
  'listinjects',
  'flushinject',
  'cut',
  'send',
  'trigger',
  'messages',
  'addswipe',
  'swipes-add',
  'swipes-count',
  'swipes-swipe',
  'del',
  'hide',
  'unhide',
  'sendas',
  'narrate',
  'continue',
  'xcard',
  'pause',
  'resume',
  'search',
]);
/** Global script variables: shared by every chat while the page is open. */
const SCRIPT_GLOBALS = new Map<string, string>();

/** The sprite label a talking head flips to while its line is read aloud (A54). */
const TALKING_LABEL = 'talking';

/** Each export's file type and ending. */
const EXPORT_FILES = {
  jsonl: { type: 'application/jsonl', ending: 'jsonl' },
  text: { type: 'text/plain', ending: 'txt' },
  epub: { type: 'application/epub+zip', ending: 'epub' },
} as const;

/** What each turn of the branch shows: who said it, which alternative, and where it forks. */
export function messageViews(
  branch: readonly ChatMessage[],
  all: readonly ChatMessage[],
  cast: ReadonlyMap<string, Pick<Character, 'name' | 'avatar'>>,
  persona: Pick<Persona, 'name' | 'avatar'> | null,
): MessageView[] {
  return branch.map((message) => {
    const character = message.speaker_character_id === null ? undefined : cast.get(message.speaker_character_id);
    // The table GM (a narrator on the gm channel) speaks as the GM, out of character.
    const speaker =
      message.role === 'user'
        ? (persona?.name ?? YOU)
        : message.role === 'character'
          ? (character?.name ?? NARRATOR)
          : message.channel === 'gm'
            ? TABLE.gm_name
            : NARRATOR;
    const avatar = message.role === 'user' ? (persona?.avatar ?? null) : (character?.avatar ?? null);
    const { siblings, index } = siblingsOf(all, message);
    return {
      id: message.id,
      role: message.role,
      channel: message.channel,
      speaker,
      avatar,
      text: message.swipes[message.swipe_index] ?? '',
      images: message.images,
      xCarded: message.x_carded,
      hidden: message.hidden,
      swipe: { index: message.swipe_index, count: message.swipes.length },
      fork: { index, count: siblings.length },
      bookmarked: message.bookmarked,
      typed: message.role === 'user' || message.generated === false,
    };
  });
}

/** At most this many decided turns follow one line before the table waits for the person. */
const DECIDE_ROUND_LIMIT = 4;
/** Turns in a row whose reply was not kept before a decided round ends (the operator, 2026-12-13). */
const DROPPED_TURNS_LIMIT = 2;
/** How many times the decision model is asked before the round falls back to the narrator. */
const DECIDE_TRIES = 3;
/** The play screen's views, as the app bar's tabs; a later view is one more entry. */
type PlayView = 'chat' | 'map';
const PLAY_VIEWS: readonly { id: PlayView; label: string; icon: typeof MessagesSquare }[] = [
  { id: 'chat', label: 'Chat', icon: MessagesSquare },
  { id: 'map', label: 'Map', icon: MapIcon },
];

function ChatSurface({ chat }: { chat: Chat }): ReactElement {
  const list = messages.useList({ chat_id: chat.id });
  // A campaign's cast is its own people, never every person in the wiki nor the old cards (the operator,
  // 2026-11-23: in a D&D tavern the hooded woman's lines were credited to Ma Delvin, a Night Hag and a 40k
  // Master of Ordnance, because unnamed dialogue was matched against ~1,100 people of every scenario).
  const cast = useCast(chat.campaign_id ?? null, { cards: chat.campaign_id == null });
  const personaList = personas.useList();
  const presetList = presets.useList();
  const endpointList = endpoints.useList();
  // Models only: search sources (A42) are endpoints too, but never asked for a reply.
  const modelList = (endpointList.data ?? []).filter((one) => !isSearchApi(one.api));
  const lorebookList = lorebooks.useList();
  const chatList = chats.useList();
  const campaignList = campaigns.useList();
  const scenarioList = scenarios.useList();
  const spriteList = characterExpressions.useList();
  const sprites = spriteList.data ?? [];
  // Who is being read aloud (A54): the stage shows them talking.
  const speaking = useSpeaking();
  const [stage, setStage] = useState<{ characterId: string; label: string } | null>(null);
  const staged =
    stage === null
      ? undefined
      : sprites.find((sprite) => sprite.character_id === stage.characterId && sprite.label === stage.label);
  const campaign = campaignList.data?.find((one) => one.id === chat.campaign_id);
  const running = scenarioList.data?.find((one) => one.id === chat.scenario_id);
  const { update: updateScenario } = scenarios.useActions();
  const [scenarioOpen, setScenarioOpen] = useState(false);
  const [rollOpen, setRollOpen] = useState(false);
  const [sheetOpen, setSheetOpen] = useState(false);
  const { toggleSidebar: toggleContext } = useSidebar('right');
  const [view, setView] = useState<PlayView>('chat');
  const [namesOpen, setNamesOpen] = useState(false);
  const entryList = lorebookEntries.useList(undefined, namesOpen);
  const { create: createEntry } = lorebookEntries.useActions();
  const scriptList = regexScripts.useList();
  const scripts = scriptList.data ?? [];
  const quickList = quickReplies.useList();
  const { create, update, remove } = messages.useActions();
  // A line meant to follow another follows the newest line written below it (useAppendChain: the fork, 2026-11-25).
  const append = useAppendChain(create);
  const { update: updateChat } = chats.useActions();
  const client = useClient();
  const reply = useReply();
  // A link to a message (`?at=`, from the library's search) opens the branch through it.
  const params = useSearchParams();
  const router = useRouter();
  const [leafId, setLeafId] = useState<string | null>(() => params.get('at'));
  const [writingAfter, setWritingAfter] = useState<{ parentId: string | null; speakerId: string } | null>(null);
  // Story checks under way (and the rewrite one may ask for): the round is still running while they do (build85's
  // suite, 2026-11-28: a reply rewritten for a story problem left the page showing the seat's line alone, nothing busy,
  // for the rewrite's 20 s of decisions, and the round was taken as over).
  const [storyChecking, setStoryChecking] = useState(0);
  // A seat change being saved (the play model): auto-reply waits for it.
  const [seatSaving, setSeatSaving] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [treeOpen, setTreeOpen] = useState(false);
  const endSession = useEndSession(chat);
  const [inspected, setInspected] = useState<InspectedPrompt | 'loading' | null>(null);
  const mobile = useIsMobile();
  const hidden = useHidden(list.data ?? [], idOf);
  const end = useRef<HTMLDivElement>(null);
  // This chat's script variables (A37): kept with the chat (its `variables`, which {{getvar}} and
  // {{setvar}} in prompts read and write too), loaded when the chat opens, saved after a script.
  const scriptLocals = useRef(new Map<string, string>(Object.entries(chat.variables)));
  // Another chat, or this chat's variables as last saved (a reply's {{setvar}} writes them too).
  useEffect(() => {
    scriptLocals.current = new Map(Object.entries(chat.variables));
  }, [chat.id, chat.variables]);
  // A script asking the person (/input, /buttons), answered through ScriptPrompt.
  const [lastRoll, setLastRoll] = useState<unknown>(null);

  // An NPC being authored for the story (features/chat/authorNpc.ts), shown as a card in the chat.
  const [authoring, setAuthoring] = useState<{ name: string; step: AuthoringStep } | null>(null);
  const [asking, setAsking] = useState<{
    prompt: string;
    options: readonly string[] | null;
    asker?: string;
    other?: boolean;
    resolve: (answer: string | null) => void;
  } | null>(null);

  // Oldest first, whatever order the back end answers in: the tree's latest leaf is the last child.
  const all = useMemo(() => [...hidden.shown].sort((a, b) => a.created_at.localeCompare(b.created_at)), [hidden.shown]);
  const leaf =
    leafId !== null && all.some((message) => message.id === leafId)
      ? (latestLeaf(all, leafId)?.id ?? leafId)
      : (activeLeaf(all)?.id ?? null);
  const branch = useMemo(() => (leaf === null ? [] : branchTo(all, leaf)), [all, leaf]);
  // The last line a server turn said it saved, until the person's next line has gone in under it, and the leaf the page
  // is on now (a send begun from an older render reads it here).
  const toldSaved = useRef<string | null>(null);
  const leafNow = useRef(leafId);
  leafNow.current = leafId;
  // A campaign (docs/DESIGN.md, The play model): its seat, sessions, rewind and fork.
  const play = useCampaign(chat, branch);
  const drawer = useDrawer();
  // The name drawer's reader: the GM seat (or a chat with no seat) reads the GM's file; a player seat reads
  // as the character it plays, or as a player with no character yet.
  const drawerViewer = useMemo<Viewer>(
    () => (chat.seat === 'gm' || chat.seat === null ? 'gm' : { personId: play.playingId ?? '' }),
    [chat.seat, play.playingId],
  );
  // How the seat may speak here and to whom beyond the room (speech_options: setting-dependent).
  const speechOptions = useSWR(
    // Once per seat, not per line or per focus (the server builds it from the sheet: never cheap).
    play.isCampaign && play.playingId !== null ? ['rpg-ai', 'speech-options', chat.id, play.playingId] : null,
    () => fetchSpeechOptions(chat.id, play.playingId ?? ''),
    { revalidateOnFocus: false, revalidateIfStale: false },
  ); // Saved model-and-preset pairs (gap 8), offered in chat settings.
  const profileList = connectionProfiles.useList();
  // Canon notices (docs/DESIGN.md, Canon warnings): the person's line as they write it, and each AI line,
  // which a warning corrects (the operator, 2026-11-22: "Canon warnings should still fire on AI lines,
  // and should be used to correct the AI"): written once more with the problem named; only a line still
  // off canon after that shows its notice.
  const [canonNotices, setCanonNotices] = useState<ReadonlyMap<string, CanonNoticeValue>>(new Map());
  /** Story checks' flags on AI lines, by line: the person chooses to rewrite or fork (qq #104, 2026-12-08). */
  const [storyFlags, setStoryFlags] = useState<ReadonlyMap<string, StoryFlagValue>>(new Map());
  /** What a check found in an AI line, flagged on it for the person to rewrite, fork or dismiss (the operator,
   * 2026-12-13: "No content should every be auto discarded. It should prompt the user like the story deviance"). */
  const flagLine = (id: string, who: string, note: string | undefined) => {
    if (note === undefined || note.trim() === '') return;
    setStoryFlags((current) => new Map(current).set(id, { note: `${who}: ${note}` }));
  };
  // The flags a line was saved with (chat_message.flags, the server's and this page's checks), shown until the person
  // picks: Dismiss clears them on the line itself; Rewrite and Fork answer them on this page.
  const answered = useRef(new Set<string>());
  const flagOf = (message: ChatMessage): StoryFlagValue | undefined => {
    const shown = storyFlags.get(message.id);
    if (shown !== undefined || answered.current.has(message.id) || !message.flags?.length) return shown;
    const who =
      message.speaker_character_id === null ? 'The GM' : (castById.get(message.speaker_character_id)?.name ?? 'A character');
    return { note: `${who}: ${message.flags.map((one) => one.note).join(' ')}` };
  };
  const unflag = (id: string) => {
    answered.current.add(id);
    setStoryFlags((current) => {
      const next = new Map(current);
      next.delete(id);
      return next;
    });
  };
  const checkLine = useCallback(
    (text: string, speaker: string, signal?: AbortSignal) =>
      checkCanon({ chat_id: chat.id, text, speaker }, signal).then((verdict) =>
        verdict === null || !verdict.checked
          ? null
          : { level: verdict.level, reason: verdict.reason, fact: verdict.fact, line: text },
      ),
    [chat.id],
  );
  // The background follows the scene (A31): the story's lines, as the scene's location reads them.
  const sceneLines = useMemo(
    () =>
      branch
        .filter((message) => !message.x_carded)
        .map((message) => ({
          text: message.swipes[message.swipe_index] ?? '',
          channel: message.channel === 'ic' || message.channel === 'roll' ? 'story' : 'table',
        })),
    [branch],
  );
  const background = useSceneBackground(chat, sceneLines);
  const castById = useMemo(() => new Map((cast.data ?? []).map((character) => [character.id, character])), [cast.data]);
  // The cast's names, for natural order (A52): a member the last story line names speaks next.
  const castNames = new Map(chat.character_ids.map((id) => [id, castById.get(id)?.name ?? '']));
  // Whom the narrator may voice (the operator, 2026-11-21: NPC speech was left in the narration):
  // the party, then every other person of the campaign, each line credited to its speaker.
  const voicedCast = [
    ...chat.character_ids.flatMap((id) => castById.get(id) ?? []),
    ...(cast.data ?? []).filter((one) => !chat.character_ids.includes(one.id)),
  ]
    .filter((one) => one.id !== play.playingId)
    .map((one) => ({ id: one.id, name: one.name, line: one.folder }));
  const everyName = (cast.data ?? []).map((one) => one.name);
  // The campaign's people, places and items, for names as links into the drawer (shares the Context
  // panel's read).
  const worldList = useSWR(chat.campaign_id ? ['rpg-ai', 'panel-entities', chat.campaign_id] : null, async () => {
    const page = await client.get('/v1/world_entity', { campaign_id: chat.campaign_id ?? '', limit: '200' });
    const rows = Reflect.get(Object(page), 'world_entities');
    return Array.isArray(rows) ? rows : [];
  });
  // Feedback on messages for manual review (ai_chat's message_feedback): offered once its read answers.
  const feedbackList = useSWR(
    ['rpg-ai', 'message-feedback', chat.id],
    async () => {
      return everyRow(client, '/v1/message_feedback', 'message_feedbacks', chat.id);
    },
    { shouldRetryOnError: false },
  );
  const feedbackGiven = useMemo(() => {
    const given = new Map<string, 'good' | 'bad'>();
    for (const row of feedbackList.data ?? []) {
      const id = Reflect.get(Object(row), 'message_id');
      const verdict = Reflect.get(Object(row), 'verdict');
      if (typeof id === 'string' && (verdict === 'good' || verdict === 'bad')) given.set(id, verdict);
    }
    return given;
  }, [feedbackList.data]);
  const feedbackOn = feedbackList.data !== undefined && feedbackList.error === undefined;
  const sendFeedback = async (messageId: string, verdict: 'good' | 'bad', reason: string, note: string) => {
    try {
      await client.post('/v1/message_feedback', {
        message_feedback: {
          message_id: messageId,
          verdict,
          ...(reason === '' ? {} : { reason }),
          ...(note === '' ? {} : { note }),
        },
      });
      notify(verdict === 'bad' ? 'Flagged for review' : 'Marked good');
      void feedbackList.mutate();
    } catch (error) {
      notify('Feedback not saved', error instanceof Error ? error.message : undefined);
    }
  };
  /** The person's mark on a message taken back: each of its rows with that verdict deleted (the operator, 2026-12-13: "I
   * can't undo a thumbs up by tapping again"). */
  const withdrawFeedback = async (messageId: string, verdict: 'good' | 'bad') => {
    const rows = (feedbackList.data ?? []).filter(
      (row) => Reflect.get(Object(row), 'message_id') === messageId && Reflect.get(Object(row), 'verdict') === verdict,
    );
    try {
      for (const row of rows) {
        const stamp = (key: string) => {
          const value: unknown = Reflect.get(Object(row), key);
          return typeof value === 'string' ? value : null;
        };
        await client.delete(`/v1/message_feedback/${stamp('id') ?? ''}`, {
          updated_at: stamp('updated_at'),
          created_at: stamp('created_at'),
        });
      }
      notify(verdict === 'good' ? 'No longer marked good' : 'Flag taken back');
    } catch (error) {
      notify('Feedback not changed', error instanceof Error ? error.message : undefined);
    } finally {
      void feedbackList.mutate();
    }
  };
  // Who the party knows by name (the wiki's known_names; the operator, 2026-11-25: "NPCs should have generic
  // descriptions unless the player knows their name which gets replaced as names are learned"): every person of
  // the world with their description and whether the party has learned their name. Without the read (an older
  // wiki), everyone counts as known, as before.
  const knownNames = useSWR(
    chat.campaign_id ? ['rpg-ai', 'known-names', chat.campaign_id] : null,
    async () => {
      const answer = await client.get(`/v1/campaign/${chat.campaign_id}/known_names`);
      const one = Object(Reflect.get(Object(answer), 'known_names') ?? answer);
      const party = Reflect.get(one, 'party');
      // No PCs, no party to learn names: a chat of the person's own characters knows everyone (as naming_for).
      return Array.isArray(party) && party.length > 0 ? new Set(party.map(String)) : null;
    },
    // Read again as the story goes: a name learned in a turn (learned in the background after it's saved) re-titles
    // every line that person has (the operator, 2026-11-26: "test the name discovery and re titling system").
    { shouldRetryOnError: false, refreshInterval: 10_000 },
  );
  const naming = useMemo(
    () =>
      (worldList.data ?? []).flatMap((row) => {
        const id = Reflect.get(Object(row), 'id');
        const name = Reflect.get(Object(row), 'name');
        const kind = Reflect.get(Object(row), 'kind');
        const unnamedAs = Reflect.get(Object(row), 'unnamed_as');
        if (kind !== 'person' || typeof id !== 'string' || typeof name !== 'string') return [];
        const party = knownNames.data ?? null;
        return [
          {
            id,
            name,
            unnamed_as: typeof unnamedAs === 'string' && unnamedAs !== '' ? unnamedAs : null,
            // The seat is always known, as the server's naming_for; the chat's cast is everyone who has spoken, so it
            // never makes a name known (the operator, 2026-11-26).
            known: party === null || party.has(id) || id === play.playingId,
          },
        ];
      }),
    [worldList.data, knownNames.data, play.playingId],
  );
  // Whom the party knows only by sight links by how it sees them, their page opened under it (EntityLinks.tsx).
  const linkable = useMemo(() => linkableEntities(worldList.data ?? [], naming), [worldList.data, naming]);
  // Each member's talkativeness (gap 7): with no one named, who speaks up next in a group.
  const castTalk = new Map(chat.character_ids.map((id) => [id, talkativenessOf(castById.get(id)?.extensions)]));
  // A group's turn order and allow-self (audit gap 6).
  const groupModes = chat.group_settings as GroupSettings;
  const turnOptions = { order: groupModes.order, allowSelf: groupModes.allow_self };
  const persona = useMemo(() => {
    const found = personaList.data ?? [];
    return found.find((one) => one.id === chat.persona_id) ?? found.find((one) => one.is_default) ?? null;
  }, [personaList.data, chat.persona_id]);
  // The draft's check, one function across renders: a new one each render restarted the Composer's check every time
  // the page re-rendered (the operator, 2026-11-26: "Established canon is looping hard").
  const draftSpeaker =
    play.playingId === null
      ? chat.seat === 'gm'
        ? 'The GM'
        : (persona?.name ?? 'The player')
      : (castById.get(play.playingId)?.name ?? 'The player');
  const checkDraft = useCallback(
    (text: string, signal: AbortSignal) => checkLine(text, draftSpeaker, signal),
    [checkLine, draftSpeaker],
  );
  const { settings } = useDeviceSettings();
  const [browserSpeaks] = useState(() => speechSupport().speak);
  // Read aloud by this device, or by a model set to speak (A29).
  const canSpeak = browserSpeaks || hasVoiceModel(endpointList.data);
  const [recapHidden, setRecapHidden] = useState(false);
  const views = messageViews(branch, all, castById, persona).filter(
    (view) => settings.showTableTalk || (view.channel !== 'ooc' && view.channel !== 'gm'),
  );
  const writing = reply.state.status === 'writing';

  useWakeLock(writing);
  // Follow the story only while the person is at its end (the operator, 2026-11-21: "It also keeps
  // trying to auto scroll all over the place"): reading back up is never pulled down.
  const following = useRef(true);
  useEffect(() => {
    const onScroll = () => {
      following.current = window.innerHeight + window.scrollY >= document.documentElement.scrollHeight - 160;
    };
    window.addEventListener('scroll', onScroll, { passive: true });
    return () => window.removeEventListener('scroll', onScroll);
  }, []);
  useEffect(() => {
    if (following.current) end.current?.scrollIntoView({ block: 'end' });
  }, [views.length, reply.state]);
  useEffect(() => {
    if (reply.state.status === 'failed') notify('No reply', reply.state.detail);
  }, [reply.state]);

  const byId = (id: string) => all.find((message) => message.id === id);
  // A saved line's shown text (its chosen swipe), '' when there is no such line.
  const shownSwipe = (message: (typeof all)[number] | undefined): string =>
    message === undefined ? '' : (message.swipes[message.swipe_index ?? 0] ?? '');

  /** Who the person chose to speak next in a group (A10); null lets the cast's order decide. */
  const [picked, setPicked] = useState<string | null>(null);

  /** Streams the next reply after `parentId`, then keeps it as a new message. */
  const replyAfter = async (parentId: string | null, path: readonly ChatMessage[], chosen?: string) => {
    // A round's own pick (the seat), else the person's pick for the next turn (A10), else the
    // cast's order; a pick is used once.
    const speakerId =
      chosen ??
      (picked !== null && chat.character_ids.includes(picked)
        ? picked
        : nextSpeaker(chat.character_ids, path, chat.muted_ids, castNames, castTalk, turnOptions));
    setPicked(null);
    if (speakerId === null) return null;
    setWritingAfter({ parentId, speakerId });
    const result = await storyWrite({
      chat_id: chat.id,
      leaf_id: parentId,
      speaker_id: speakerId,
      structured: STRUCTURED_TURNS,
    });
    setWritingAfter(null);
    if (result?.saved !== undefined) return takeSaved(result);
    if (result === null || result.text.trim() === '') return null;
    const saved = await append({
      chat_id: chat.id,
      generated: true,
      parent_id: parentId,
      role: 'character',
      speaker_character_id: speakerId,
      // A group reply that opens with its own "Name:" loses it, as in SillyTavern.
      swipes: [thought(result, stored(withoutSpeakerPrefix(result.text, castById.get(speakerId)?.name ?? ''), 'ai_output'))],
      revision: (Reflect.get(result, 'revision') as Revision | null | undefined) ?? null,
      flags: (Reflect.get(result, 'flags') as OutputFlag[] | null | undefined) ?? null,
    });
    labelSaved(saved.id);
    flagLine(saved.id, castById.get(speakerId)?.name ?? 'A character', Reflect.get(result, 'flag') as string | undefined);
    const replyCanon = Reflect.get(result, 'canon') as CanonNoticeValue | null | undefined;
    if (replyCanon) setCanonNotices((current) => new Map(current).set(saved.id, replyCanon));
    setLeafId(saved.id);
    noteCost(saved.id, result);
    void showExpression(speakerId, saved.swipes[0] ?? '');
    autoTranslate(saved.id, saved.swipes[0] ?? '');
    return saved;
  };

  /** The speaker's sprite for how the line feels (A4), when they have sprites and this device shows them. */
  const showExpression = async (characterId: string, text: string) => {
    if (!settings.showExpressions || !sprites.some((sprite) => sprite.character_id === characterId)) return;
    const label = await expressionFor(chat.id, characterId, text).catch(() => null);
    setStage(label === null ? null : { characterId, label });
  };

  /** Translations shown under messages (A43), by message; kept only while the chat is open. */
  const [translations, setTranslations] = useState<
    ReadonlyMap<string, { status: 'writing' } | { status: 'done'; text: string } | { status: 'failed'; reason: string }>
  >(new Map());
  const [language] = useState(() => deviceLanguage());
  const setTranslation = (
    id: string,
    value: { status: 'writing' } | { status: 'done'; text: string } | { status: 'failed'; reason: string } | null,
  ) =>
    setTranslations((current) => {
      const next = new Map(current);
      if (value === null) next.delete(id);
      else next.set(id, value);
      return next;
    });
  const translateMessage = async (id: string, text: string) => {
    setTranslation(id, { status: 'writing' });
    try {
      setTranslation(id, { status: 'done', text: await translateText(chat.id, text, language) });
    } catch (error) {
      setTranslation(id, {
        status: 'failed',
        reason: error instanceof Error ? error.message : 'The translation could not be written',
      });
    }
  };
  /** Every new reply translated as it is written, when this device asks for it (A43): the reply, not its reasoning. */
  const [repliesWritten, setRepliesWritten] = useState(0);
  const autoTranslate = (id: string, text: string) => {
    // Each reply written also runs the after-reply quick reply (A38).
    setRepliesWritten((count) => count + 1);
    const reply = splitReasoning(text).reply;
    if (settings.autoTranslate && reply.trim() !== '') void translateMessage(id, reply);
  };
  const translationOf = (id: string) => {
    const found = translations.get(id);
    return found?.status === 'done' ? { ...found, onHide: () => setTranslation(id, null) } : found;
  };

  /**
   * Reads `text` in `voice` (A29): by the model set to speak when the person has one (server voices),
   * else by this device; a server failure says why and falls back to the device. `done` runs once
   * the line has ended, however it ended.
   */
  const speakLine = (text: string, voice: CharacterVoice, done: () => void, style: SpeechStyle = {}) => {
    if (!hasVoiceModel(endpointList.data)) {
      if (!speak(text, voice, done)) done();
      return;
    }
    speakOnServer(text, voice, done, style)
      .then((spoke) => {
        if (!spoke) done();
      })
      .catch((error: unknown) => {
        notify('Not read aloud', error instanceof Error ? error.message : undefined);
        if (!speak(text, voice, done)) done();
      });
  };

  // Each reading gets a number; a part of an older one never starts once a newer one has.
  const reading = useRef(0);

  /**
   * Reads a line aloud, voice-acted (the operator, 2026-11-20): narration in the narrator's voice
   * (this device's setting), and each quote in the voice of whoever is named beside it, a character
   * in the chat or an NPC of the running scenario. A quote with no one named is the speaker's own:
   * the character whose reply it is, or the narrator for the GM's lines.
   */
  /** A line's parts as read aloud, and each part's voice. */
  const voicePlan = (characterId: string | null, text: string) => {
    const npcs = running?.cast ?? [];
    const members = chat.character_ids.flatMap((id) => castById.get(id) ?? []);
    const own = characterId === null ? null : (castById.get(characterId)?.name ?? null);
    const names = [...members.map((one) => one.name), ...npcs.map((npc) => npc.name), ...naming.map((one) => one.name)];
    // Structured lines read by kind: speech in its speaker's voice, actions and narration in the narrator's (the
    // operator, 2026-11-25); prose (a plain chat, an older line) by its quotes.
    const structured = readLines(text, own === null ? names : [own, ...names]);
    const parts =
      structured === null
        ? voiceParts(text, names, own)
        : structuredVoiceParts(structured, (name) => caption(shownName(name, naming)));
    const voiceFor = (name: string | null): CharacterVoice => {
      if (name === null) return settings.narratorVoice;
      const member = members.find((one) => one.name === name);
      // A campaign's people are wiki persons: their own voice (tts_voice) is read by the server.
      if (member !== undefined)
        return chat.campaign_id ? { ...voiceOf(member.extensions), speakerId: member.id } : voiceOf(member.extensions);
      const npc = npcs.find((one) => one.name === name);
      if (npc?.voice !== undefined) return voiceFrom(npc.voice);
      // Anyone else of the campaign (an NPC met in play) speaks in their own voice too, never the narrator's.
      const person = chat.campaign_id ? naming.find((one) => one.name === name) : undefined;
      return person === undefined ? settings.narratorVoice : { ...settings.narratorVoice, speakerId: person.id };
    };
    return { parts, voiceFor };
  };
  /** Every part's audio made now, so a tap plays it without a wait (the server's voices only). */
  const prepareAloud = (characterId: string | null, text: string) => {
    if (!hasVoiceModel(endpointList.data)) return;
    const { parts, voiceFor } = voicePlan(characterId, text);
    for (const part of parts) prefetchSpeech(part.text, voiceFor(part.speaker), part);
  };

  const readAloud = (characterId: string | null, text: string, onDone?: () => void) => {
    reading.current += 1;
    const run = reading.current;
    // The stage shows the speaker talking while the line is read (A54).
    const speaker = characterId ?? '';
    const finished = () => {
      if (reading.current !== run) return;
      speakingStore.end(speaker);
      onDone?.();
    };
    speakingStore.start(speaker);
    const { parts, voiceFor } = voicePlan(characterId, text);
    const next = (index: number) => {
      const part = parts[index];
      if (reading.current !== run) return;
      if (part === undefined) {
        finished();
        return;
      }
      // The next part's audio is fetched while this one plays.
      const following = parts[index + 1];
      if (following !== undefined && hasVoiceModel(endpointList.data))
        prefetchSpeech(following.text, voiceFor(following.speaker), following);
      speakLine(part.text, voiceFor(part.speaker), () => next(index + 1), part);
    };
    next(0);
  };

  /**
   * Reading on from a message to the end of the story (the operator, 2026-11-23: "an option to play a single
   * message or play through to the end"): each story line in turn, in its speaker's voice.
   */
  const readThrough = (fromId: string) => {
    const start = branch.findIndex((one) => one.id === fromId);
    const lines = branch
      .slice(start === -1 ? 0 : start)
      .filter((one) => one.channel === 'ic' && !one.x_carded && !one.hidden);
    const step = (index: number) => {
      const line = lines[index];
      if (line === undefined) return;
      readAloud(line.speaker_character_id, line.swipes[line.swipe_index ?? 0] ?? '', () => step(index + 1));
    };
    step(0);
  };
  /**
   * Voice as each reply is final (the operator, 2026-11-23: "pregenerate voice clips as soon as the canonical
   * text is ready and/or autoplay"): with nothing being written, each story reply not yet handled is prepared,
   * and with autoplay read in turn. What the chat held when it opened is never played.
   */
  const voicedIds = useRef<Set<string> | null>(null);
  const [readingDone, setReadingDone] = useState(0);
  const autoplayQueue = useRef<{ characterId: string | null; text: string }[]>([]);
  const autoplaying = useRef(false);
  const playQueued = () => {
    const line = autoplayQueue.current.shift();
    if (line === undefined) {
      autoplaying.current = false;
      // Screenless play listens once the reading is done.
      setReadingDone((n) => n + 1);
      return;
    }
    autoplaying.current = true;
    readAloud(line.characterId, line.text, playQueued);
  };
  useEffect(() => {
    const story = branch.filter((one) => one.channel === 'ic' && one.role !== 'user' && !one.x_carded && !one.hidden);
    if (voicedIds.current === null) {
      // Screenless play reads the campaign from its start; otherwise what the chat held when it opened is never played.
      voicedIds.current = new Set(settings.screenless ? [] : story.map((one) => one.id));
      if (!settings.screenless) return;
    }
    const mode = settings.screenless ? 'autoplay' : settings.voiceMode;
    if (writing || mode === 'off') return;
    for (const line of story) {
      if (voicedIds.current.has(line.id)) continue;
      voicedIds.current.add(line.id);
      const text = line.swipes[line.swipe_index ?? 0] ?? '';
      if (text.trim() === '') continue;
      if (mode === 'prepare') prepareAloud(line.speaker_character_id, text);
      else {
        prepareAloud(line.speaker_character_id, text);
        autoplayQueue.current.push({ characterId: line.speaker_character_id, text });
      }
    }
    if (mode === 'autoplay' && !autoplaying.current) playQueued();
    // eslint-disable-next-line react-hooks/exhaustive-deps -- runs when the story or the writing changes; the handlers read the latest state.
  }, [branch, writing, settings.voiceMode, settings.screenless]);

  /** A spoken turn sorted by the server's reformat model into say, do and out of game (voice_turn). */
  const voiceTurn = async (phrase: string): Promise<readonly VoicedItem[]> => {
    // A spoken turn sorted by the server's reformat model into say, do and out of game (voice_turn).
    const answer = await client.post('/v1/ai_chat/voice_turn', { voice_turn: { chat_id: chat.id, text: phrase } });
    const rows = Reflect.get(Object(Reflect.get(Object(answer), 'voice_turn')), 'items');
    return (Array.isArray(rows) ? rows : []).flatMap((row): VoicedItem[] => {
      const kind = Reflect.get(Object(row), 'kind');
      const text = Reflect.get(Object(row), 'text');
      if (typeof text !== 'string' || !['say', 'do', 'ooc', 'narrate'].includes(String(kind))) return [];
      const speaker = Reflect.get(Object(row), 'speaker_id');
      const target = Reflect.get(Object(row), 'target_id');
      return [
        {
          kind: kind as VoicedItem['kind'],
          speakerId: typeof speaker === 'string' ? speaker : null,
          targetId: typeof target === 'string' ? target : null,
          text,
        },
      ];
    });
  };

  /** Stops whatever is being read (the operator, 2026-11-23: "There's no stop button for the voice"). */
  const stopReading = () => {
    reading.current += 1;
    autoplayQueue.current = [];
    autoplaying.current = false;
    stopSpeaking();
    stopServerSpeech();
    const now = speakingStore.snapshot();
    if (now !== null) speakingStore.end(now);
  };

  /** Text as saved, after the regex scripts that change what is stored (A33). */
  const stored = (text: string, placement: RegexPlacement) => applyRegex(text, scripts, placement, 'stored');

  /** A note the GM proposed (A11), kept once a player adds it; never added by the GM itself. */
  const addNote = async (note: ProposedNote) => {
    if (hasNote(chat.table_notes, note)) return;
    if (chat.table_notes.length >= LIMITS.table_notes) {
      notify('Table notes are full', 'Remove one in Chat settings first.');
      return;
    }
    await updateChat(chat, { table_notes: [...chat.table_notes, note] });
    notify('Added to the table notes');
  };

  /** A slash command from the composer (A37): each one something the chat already does. */
  /**
   * An STscript line (A37), run by the interpreter: its lines go on one after another from the
   * branch's end (each new line the parent of the next), and the other commands run as typed.
   * Variables last while the chat is open; global ones while the page is.
   */
  const runUserScript = async (script: string, setInput?: (text: string) => void) => {
    // The branch as the script changes it: React's state is a step behind within one run.
    let parent = leaf;
    // The chat as this script last saved it: each /inject or /flushinject builds on the one before.
    let scriptChat = chat;
    let path: ChatMessage[] = [...branch];
    const addLine = async (fields: Omit<Parameters<typeof create>[0], 'chat_id' | 'parent_id'>) => {
      const saved = await append({ ...fields, chat_id: chat.id, parent_id: parent });
      parent = saved.id;
      path = [...path, saved];
      setLeafId(saved.id);
    };
    const speakerName = (message: ChatMessage) =>
      message.role === 'user'
        ? (persona?.name ?? DEFAULT_USER_NAME)
        : message.role === 'character'
          ? (castById.get(message.speaker_character_id ?? '')?.name ?? NARRATOR)
          : NARRATOR;
    const lastReply = () => {
      const last = path.at(-1);
      if (last === undefined || last.role !== 'character') throw new Error('The last line is not a reply');
      return last;
    };
    const names = {
      char: castById.get(chat.character_ids[0] ?? '')?.name ?? NARRATOR,
      user: persona?.name ?? DEFAULT_USER_NAME,
    };
    const result = await runScript(script, {
      actions: SCRIPT_ACTIONS,
      locals: scriptLocals.current,
      globals: SCRIPT_GLOBALS,
      macros: (text) => expandMacros(text, names),
      echo: (text) => notify(text),
      setInput,
      ask: (prompt, options) => new Promise((resolve) => setAsking({ prompt, options, resolve })),
      act: async ({ name, text, args }) => {
        if (name === 'sys') {
          await addLine({ role: 'narrator', channel: 'ic', swipes: [text] });
          return undefined;
        }
        // /gen and /genraw pipe the model's answer on; /sysgen keeps it as a narrator line (audit gap 5).
        if (name === 'gen' || name === 'genraw' || name === 'sysgen') {
          const answer = await genText({
            chat_id: chat.id,
            leaf_id: parent,
            speaker_id: nextSpeaker(chat.character_ids, path, chat.muted_ids, castNames, castTalk, turnOptions),
            prompt: text,
            raw: name === 'genraw',
          });
          if (name !== 'sysgen') return answer;
          await addLine({ role: 'narrator', channel: 'ic', swipes: [answer] });
          return undefined;
        }
        // The chat's injections (audit gap 5): set, listed and flushed, kept with the chat.
        if (name === 'inject' || name === 'flushinject') {
          const current = scriptChat.injections as unknown as Injection[];
          const next = name === 'inject' ? withInjection(current, args, text) : withoutInjection(current, args.id ?? text);
          scriptChat = await updateChat(scriptChat, { injections: next as unknown as Record<string, unknown>[] });
          return undefined;
        }
        // /cut (audit gap 5): the lines named leave the chat; the ones after them carry on without them.
        if (name === 'cut') {
          const doomed = new Set(cutIndexes(text, path.length).map((index) => (path[index] as ChatMessage).id));
          if (doomed.size === 0) return undefined;
          await cutMessages([...doomed]);
          path = path.filter((message) => !doomed.has(message.id));
          parent = path.at(-1)?.id ?? null;
          setLeafId(parent);
          await list.mutate();
          return undefined;
        }
        if (name === 'listinjects') return injectionsText(scriptChat.injections as unknown as Injection[]);
        // A comment (audit gap 5): kept in the chat as a system line the model never reads.
        if (name === 'comment') {
          await addLine({ role: 'system', channel: 'system', swipes: [text] });
          return undefined;
        }
        // The chat's own lines and replies, as SillyTavern's message commands do them (A37).
        if (name === 'send') {
          await addLine({ role: 'user', channel: 'ic', swipes: [stored(text, 'user_input')] });
          return undefined;
        }
        if (name === 'trigger') {
          const saved = await replyAfter(parent, path);
          if (saved !== null) {
            parent = saved.id;
            path = [...path, saved];
          }
          return undefined;
        }
        if (name === 'messages') {
          const lines = path.map((message) => ({
            name: speakerName(message),
            text: message.swipes[message.swipe_index] ?? '',
          }));
          return messagesText(lines, text, args.names !== 'off');
        }
        if (name === 'addswipe' || name === 'swipes-add') {
          const last = lastReply();
          const saved = await update(last, { swipes: [...last.swipes, text], swipe_index: last.swipes.length });
          path = [...path.slice(0, -1), saved];
          return undefined;
        }
        if (name === 'swipes-count') return String(lastReply().swipes.length);
        if (name === 'swipes-swipe') {
          const last = lastReply();
          const saved = await update(last, { swipe_index: (last.swipe_index + 1) % last.swipes.length });
          path = [...path.slice(0, -1), saved];
          return undefined;
        }
        if (name === 'hide' || name === 'unhide') {
          // As SillyTavern's: the lines a range names stay on screen, out of (or back in) the prompt.
          const hidden = name === 'hide';
          for (const message of toggled(path, text, hidden)) {
            const saved = await update(message, { hidden });
            path = path.map((one) => (one.id === saved.id ? saved : one));
          }
          return undefined;
        }
        if (name === 'del') {
          const count = deleteCount(text, path.length);
          for (const message of path.slice(path.length - count).reverse()) await remove(message);
          path = path.slice(0, path.length - count);
          parent = path.at(-1)?.id ?? null;
          setLeafId(parent);
          return undefined;
        }
        if (name === 'sendas') {
          const parsed = parseCommand(`/sendas ${args.name === undefined ? text : `"${args.name}" ${text}`}`, [
            ...castNames.values(),
          ]);
          const character = parsed !== null && !('unknown' in parsed) && parsed.name === 'sendas' ? parsed : null;
          const id = chat.character_ids.find(
            (one) => castById.get(one)?.name.toLowerCase() === character?.character.toLowerCase(),
          );
          if (character === null || id === undefined) throw new Error(`/sendas: no one by that name in this chat`);
          await addLine({
            role: 'character',
            channel: 'ic',
            speaker_character_id: id,
            swipes: [stored(character.text, 'ai_output')],
          });
          return undefined;
        }
        // In a script, /search hands its block on as the pipe, as SillyTavern's /websearch does.
        if (name === 'search') return (await searchWeb(text)).context;
        const command = parseCommand(`/${name}`);
        if (command !== null && !('unknown' in command)) await runCommand(command);
        return undefined;
      },
    }).catch((error: unknown) => ({ pipe: '', stopped: error instanceof Error ? error.message : 'The script failed' }));
    if (result.stopped !== null) notify('The script stopped', result.stopped);
    // What /setvar changed is kept with the chat, so the next visit (and the prompt's {{getvar}}) sees it.
    const variables = Object.fromEntries(scriptLocals.current);
    if (!sameVariables(variables, chat.variables)) {
      // The chat as saved now: a line the script added moved its version on (If-Match).
      const current = async () => chatSchema.parse(Reflect.get(Object(await client.get(`/v1/chat/${chat.id}`)), 'chat'));
      const failed = await writeProblem(
        current().then((latest) => updateChat(latest, { variables })),
        'The script variables were not saved',
      );
      if (failed !== null) notify('The script variables were not saved', failed);
    }
  };

  const runCommand = async (command: Command) => {
    switch (command.name) {
      case 'sys': {
        const saved = await append({
          chat_id: chat.id,
          parent_id: leaf,
          role: 'narrator',
          channel: 'ic',
          swipes: [command.text],
        });
        setLeafId(saved.id);
        return;
      }
      case 'sendas': {
        const id = chat.character_ids.find(
          (one) => castById.get(one)?.name.toLowerCase() === command.character.toLowerCase(),
        );
        if (id === undefined) {
          notify(`${command.character} is not in this chat`);
          return;
        }
        const saved = await append({
          chat_id: chat.id,
          parent_id: leaf,
          role: 'character',
          speaker_character_id: id,
          swipes: [stored(command.text, 'ai_output')],
        });
        setLeafId(saved.id);
        return;
      }
      case 'narrate':
        await narrate();
        return;
      case 'continue': {
        const last = branch.at(-1);
        if (last?.role === 'character') await continueMessage(last);
        else notify('Nothing to continue', 'The last line is not a character’s.');
        return;
      }
      case 'impersonate':
        // The composer fills its own box for /impersonate; reached only without a cast.
        notify('Nobody to write as', 'Add a character to the chat first.');
        return;
      case 'xcard':
        await xCardLatest();
        return;
      case 'pause':
      case 'resume':
        if (chat.paused !== (command.name === 'pause')) await updateChat(chat, { paused: command.name === 'pause' });
        notify(command.name === 'pause' ? 'Paused' : 'Resumed');
        return;
      case 'search': {
        // A42: the results are kept as a system line in the story, read by the next reply.
        const found = await searchWeb(command.query).catch((error: unknown) => {
          notify('No search', error instanceof Error ? error.message : undefined);
          return null;
        });
        if (found === null) return;
        if (found.context === '') {
          notify('Nothing found', `No results for “${command.query}”.`);
          return;
        }
        const saved = await append({
          chat_id: chat.id,
          parent_id: leaf,
          role: 'system',
          channel: 'ic',
          swipes: [found.context],
        });
        setLeafId(saved.id);
        return;
      }
      case 'help':
        notify('Commands', COMMAND_HELP.map(([usage, what]) => `${usage}: ${what}`).join('\n'));
        return;
    }
  };

  /** What each reply written in this visit cost (AP5), by message id. */
  const [replyCost, setReplyCost] = useState<ReadonlyMap<string, ReplyStats>>(new Map());
  /**
   * The round in play (the operator, 2026-11-22: "my lines were auto regenerated and ignored. A 2/2 was
   * created that discarded them"): the person's line starts a new one, stopping the one under way, and
   * whatever the old one still produces is dropped, never saved under the leaf it began from (which
   * made a sibling of the person's line and moved the view to it).
   */
  const roundRef = useRef(0);
  /**
   * Whether the conversation is being processed (the operator, 2026-11-24: "There should be an endpoint for
   * 'conversation processing in progress' that the page calls to determine whether to show the stop button"):
   * the server's answer (GET /v1/ai_chat/processing, generation, formatting and decisions), or, where it
   * has none, the round this page runs. Read often while anything runs, and when the page comes back.
   */
  // Whether this page's round runs, for the poll's interval (a ref: read when SWR schedules the next read).
  const localBusy = useRef(false);
  const processing = useSWR(
    ['rpg-ai', 'processing', chat.id],
    async () => {
      try {
        // {processing: {processing, stage, started_at, purpose}} (Parity, 2026-11-24).
        const answer = Reflect.get(Object(await client.get('/v1/ai_chat/processing', { chat_id: chat.id })), 'processing');
        const stage = Reflect.get(Object(answer), 'stage');
        return {
          processing: answer === true || Reflect.get(Object(answer), 'processing') === true,
          stage: typeof stage === 'string' ? stage : null,
        };
      } catch {
        return null;
      }
    },
    { refreshInterval: (last) => (localBusy.current || last?.processing === true ? 1500 : 0), shouldRetryOnError: false },
  );
  /** The decision model labels a saved story line (who acts, speech or action, its icon), then it re-renders. */
  /**
   * A line's labels are asked after the round's own decisions have answered, never alongside them: the decision
   * model's queue is shared, and a long label call held each round's scene step for 38–47 s (Parity, 2026-11-24,
   * from the operator's chat). While a round runs, the lines wait here, and go when it ends.
   */
  const roundsRunning = useRef(0);
  const labelsWaiting = useRef<string[]>([]);
  // One label call at a time, a line not asked twice while it waits (build60's live run, 2026-11-24: a round's end let 20 go at once,
  // and on a two-core server the seat's own save waited behind them past a minute).
  const labelQueue = useRef<Promise<void>>(Promise.resolve());
  const labelAsked = useRef(new Set<string>());
  const labelNow = (id: string) => {
    if (labelAsked.current.has(id)) return;
    labelAsked.current.add(id);
    labelQueue.current = labelQueue.current
      .then(() => labelLines(chat.id, id))
      .then((labelled) => {
        if (labelled) void list.mutate();
      })
      .catch(() => undefined)
      // Once answered it may be asked again (a line written anew keeps its id).
      .finally(() => labelAsked.current.delete(id));
  };
  const labelSaved = (id: string) => {
    if (roundsRunning.current > 0) labelsWaiting.current.push(id);
    else labelNow(id);
  };
  const afterRound = <T,>(work: Promise<T>): Promise<T> => {
    roundsRunning.current += 1;
    return work.finally(() => {
      roundsRunning.current -= 1;
      if (roundsRunning.current > 0) return;
      const waiting = labelsWaiting.current;
      labelsWaiting.current = [];
      for (const id of waiting) labelNow(id);
    });
  };
  /**
   * The step the round is on (the operator, 2026-11-22: "my last message didn't seem to trigger a
   * response. Can we get a progress indicator for the decision model calls etc?"): shown under the
   * story while the table thinks, so a quiet round says where it is.
   */
  const [roundStep, setRoundStep] = useState<string | null>(null);
  // The decision models' calls, kept, grouped under the message each was about (GET /v1/decision_call);
  // read again when a turn ends, and while one runs.
  // Per chat: the calls read so far, by id.
  const knownCalls = useRef(new Map<string, Map<string, unknown>>());
  const decisionList = useSWR(
    ['rpg-ai', 'decision-calls', chat.id],
    async () => {
      // Every one of them (the operator, 2026-11-24: they "do not persist" once the chat passed a page), read
      // newest first only as far as anything new or running (decisionRows.ts: reading all, every 2 s, held the
      // server up).
      const known = knownCalls.current.get(chat.id) ?? new Map<string, unknown>();
      knownCalls.current.set(chat.id, known);
      // A small page once the chat's calls are known: a poll every 2 s read 200 calls with their whole state each time
      // (build97's Tavern Start: 704 reads, 253 MB, in one page's hour), when only the newest few can have changed.
      return newestRows(
        (path, query) => client.get(path, query),
        '/v1/decision_call',
        'decision_calls',
        chat.id,
        known,
        known.size === 0 ? 200 : 20,
      );
    },
    { shouldRetryOnError: false, refreshInterval: writing || roundStep !== null ? 2000 : 0 },
  );
  const decisionsByMessage = useMemo(() => {
    // Under the message each was about; one the server tied to no message goes under the last message made
    // before it (the operator: "an icon under the prior message").
    const messages = [...(list.data ?? [])].sort((a, b) => a.created_at.localeCompare(b.created_at));
    const priorTo = (at: string): string | null => {
      let found: string | null = null;
      for (const message of messages) {
        if (message.created_at > at) break;
        found = message.id;
      }
      return found;
    };
    const by = new Map<string, DecisionCall[]>();
    for (const row of decisionList.data ?? []) {
      const call = readDecisionCall(row);
      if (call === null) continue;
      const under = call.messageId ?? (call.createdAt === '' ? null : priorTo(call.createdAt));
      if (under === null) continue;
      by.set(under, [...(by.get(under) ?? []), call]);
    }
    return by;
  }, [decisionList.data, list.data]);
  const during = async <T,>(label: string, work: Promise<T>): Promise<T> => {
    setRoundStep(label);
    // Each step on the request timeline beside its requests, to the millisecond (the operator, 2026-11-26).
    const ended = timeStep(label);
    try {
      return await work;
    } finally {
      ended();
      setRoundStep((now) => (now === label ? null : now));
    }
  };
  const timedWrite = async (request: Parameters<typeof reply.write>[0]) => {
    const mine = roundRef.current;
    const { value, seconds } = await timed(() => reply.write(request));
    if (roundRef.current !== mine) return null;
    return value === null ? null : { ...value, seconds };
  };
  /**
   * What was being written stays on screen until the chat's list holds what it became (the operator,
   * 2026-11-24: "It can't disappear mid generation or while waiting for formatting"): when the stream
   * ends, its last parts are held, and let go only once the list changes (the saved, formatted lines have
   * landed), a new reply starts, or the reply failed (nothing was saved to wait for).
   */
  const lastParts = useRef<StreamPart[]>([]);
  const [held, setHeld] = useState<{
    parts: StreamPart[];
    list: unknown;
    speakerId: string;
    parentId: string | null;
    known: ReadonlySet<string>;
  } | null>(null);
  const wasWriting = useRef<{ parentId: string | null; speakerId: string } | null>(null);
  // The lines listed when the reply began: a line under its parent that is not among them is the reply, saved.
  const knownAtWrite = useRef<ReadonlySet<string>>(new Set());
  useEffect(() => {
    const before = wasWriting.current;
    wasWriting.current = writingAfter;
    if (before === null && writingAfter !== null) knownAtWrite.current = new Set((list.data ?? []).map(idOf));
    // The hold follows the stream's own end (an outside event this effect syncs to), so it is set here; deriving it
    // in render would read lastParts during render and lose the reply between the stream's end and the saved lines.
    // While a reply is written the stream shows, not the hold; a new hold replaces the old, and a hold is let go
    // once the list moves (stillHeld), so nothing need clear it here.
    if (writingAfter !== null) return;
    if (before !== null && reply.state.status !== 'failed' && lastParts.current.some((part) => part.text.trim() !== ''))
      // eslint-disable-next-line react-hooks/set-state-in-effect -- synced to the stream's end, see above
      setHeld({
        parts: lastParts.current,
        list: list.data,
        speakerId: before.speakerId,
        parentId: before.parentId,
        known: knownAtWrite.current,
      });
  }, [writingAfter, reply.state.status, list.data]);
  /**
   * A story reply, kept whole and in character (the operator, 2026-11-21): a reply that steps out of
   * the story ("I apologize… let me continue") is written once more with that span forbidden, and every
   * reply is cut back to its last complete sentence, so a cut-off never reaches the story.
   */
  // The chat's controls live in the app bar (the operator, 2026-11-21: "A lot of it should be in the
  // app bar. The scenario name isn't important in-game"); without one, a sticky bar of their own.
  const appBar = useSyncExternalStore(
    noSubscription,
    () => document.getElementById(APP_BAR_ACTIONS),
    () => null,
  );
  const inAppBar = (controls: ReactElement) =>
    appBar !== null ? (
      createPortal(<div className='flex min-w-0 flex-nowrap items-center justify-end gap-0.5'>{controls}</div>, appBar)
    ) : (
      <div className='sticky top-12 z-20 mx-auto flex w-full max-w-3xl flex-wrap items-center justify-end gap-1 bg-background/95 px-3 py-2 backdrop-blur'>
        {controls}
      </div>
    );
  // The right-hand sidebar's context, from this chat (components/play/ContextPanel.tsx).
  const contextCast = chat.character_ids.flatMap((id) => {
    const member = castById.get(id);
    return member === undefined ? [] : [{ id, name: member.name, line: member.folder, picture: member.avatar ?? null }];
  });
  const contextRecent = branch.slice(-8).map((message) => ({
    speaker_id: message.speaker_character_id,
    text: message.swipes[message.swipe_index ?? 0] ?? '',
  }));
  const contextKey = JSON.stringify([
    chat.campaign_id,
    contextCast,
    play.playingId,
    contextRecent,
    lastRoll,
    chat.seat,
    naming,
  ]);
  const actRef = useRef<(line: string, targetId: string | null) => void>(() => undefined);
  const act = useCallback((line: string, targetId: string | null) => actRef.current(line, targetId), []);
  useEffect(() => {
    setContextPanel({
      campaignId: chat.campaign_id ?? null,
      cast: contextCast,
      seatId: play.playingId,
      recent: contextRecent,
      lastRoll,
      onAct: act,
      gm: chat.seat === 'gm',
      naming,
    });
    // Only when what it shows changes.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [contextKey]);
  useEffect(() => () => setContextPanel(null), []);
  // The seat changes from beside Say and Do, in the bottom drawer (the operator, 2026-11-22).
  const seatSwitch = play.isCampaign ? (
    <SeatSwitch
      seat={play.playingId}
      party={chat.character_ids.flatMap((id) => {
        const character = castById.get(id);
        return character === undefined
          ? []
          : [
              {
                id,
                name: character.name,
                avatar: character.avatar,
                pc: character.tags.includes(PARTY_TAG),
                line: character.folder,
              },
            ];
      })}
      everyone={(cast.data ?? []).map((character) => ({
        id: character.id,
        name: character.name,
        avatar: character.avatar,
        pc: character.tags.includes(PARTY_TAG),
        line: character.folder,
      }))}
      onChange={(next) => {
        setSeatSaving(true);
        void play
          .setSeat(next, (id) => castById.get(id)?.tags.includes(PARTY_TAG) ?? false)
          // The new seat's character on the current scene (place_party places whoever isn't on it, the seat first):
          // a party member the story walked off while the AI played them was never put back when the person took
          // their seat (build94's suite, The Tavern Start: Fennick Quill's token removed three times, then gone).
          .then(async () => {
            if (!play.isCampaign) return;
            if ((await placeParty(chat.id)) !== null)
              await globalMutate((key) => typeof key === 'string' && /token|scene/.test(key));
          })
          .catch((error: unknown) => notify('The seat was not changed', error instanceof Error ? error.message : undefined))
          .finally(() => setSeatSaving(false));
      }}
    />
  ) : null;
  const streamText = reply.state.status === 'writing' ? reply.state.text : '';
  // The AI never writes the person's character (the operator, 2026-11-21: "it just did an entire
  // novel including both acting and speaking for my character"): the moment a line opens with the
  // seat's name, the reply stops there; what came before is kept, and the save cuts at the seat.
  const streamSeat = play.playingId === null ? '' : (castById.get(play.playingId)?.name ?? '');
  // Once per reply: the effect runs again as the stream grows, and every run sent another stop (two turn_stops a
  // turn in prod's log, 2026-11-25).
  const seatStopped = useRef(false);
  const listRef = useRef(list);
  useEffect(() => {
    listRef.current = list;
  });
  useEffect(() => {
    if (streamText === '') seatStopped.current = false;
    if (streamText === '' || streamSeat === '' || seatStopped.current) return;
    const first = streamSeat.split(/\s+/)[0] ?? '';
    const forms = first.length >= 3 && first !== streamSeat ? [streamSeat, first] : [streamSeat];
    // Only the seat's own turn stops it: a structured line in their name (`Name:`, `Name (to …)`,
    // `Name (at …)`) or a roleplay action (`*Name …`). Prose that happens to them ("Tessaly is thrown
    // against the bulkhead") goes on (the operator, 2026-11-21: "Things need to still happen to my
    // character, just not by my character"); the save's check cuts what they'd do themselves.
    const opens = (line: string) =>
      forms.some(
        (form) =>
          line.startsWith(`*${form} `) ||
          [':', ' (to ', ' (at ', ' (vox', ' (voxcast'].some((next) => line.startsWith(`${form}${next}`)),
      );
    const lines = streamText
      .split('\n')
      .slice(1)
      .map((line) => line.trim());
    if (lines.some(opens)) {
      // On a server turn the stop reaches the server, which keeps what came before the seat's line (cut there,
      // as a whole reply is) and saves it (Konnor's play on prod, 2026-11-25: every narration that reached
      // "Fennick Quill (to …)" was stopped before its save, and none was kept). The list is read again once
      // the server has saved it.
      seatStopped.current = true;
      reply.stop();
      window.setTimeout(() => void listRef.current.mutate(), 2000);
    }
  }, [streamText, streamSeat, reply]);
  const streamItems = reply.state.status === 'writing' ? (reply.state.items ?? []) : [];
  const streamParts: StreamPart[] = (() => {
    // A structured stream (schema-constrained): each item is shown under its speaker as it comes.
    if (streamItems.length > 0) {
      const runs: { speaker_id: string | null; text: string; name?: string }[] = [];
      for (const item of streamItems) {
        const who = item.kind === 'say' || item.kind === 'do' ? (item.speaker ?? null) : null;
        const line =
          item.kind === 'location'
            ? ''
            : item.kind === 'say'
              ? `${who ?? ''} (${item.manner !== null && item.manner !== 'speak' ? `${item.manner} ` : ''}to ${item.target ?? 'everyone'}): "${item.text}"`
              : item.kind === 'do'
                ? `${who ?? ''} ${item.text}`
                : item.text;
        const last = runs.at(-1);
        if (last !== undefined && (last.name ?? null) === who) last.text += `\n${line}`;
        else runs.push({ speaker_id: item.speaker_id, text: line, ...(who === null ? {} : { name: who }) });
      }
      return runs;
    }
    if (writingAfter?.speakerId !== NARRATOR_TURN || streamText === '')
      return [{ speaker_id: null as string | null, text: streamText }];
    const seatName = play.playingId === null ? '' : (castById.get(play.playingId)?.name ?? '');
    const castList = voicedCast;
    // Each present person's action is their action line as it streams, not only once the reformat has sorted it (the
    // operator, 2026-12-04: "That last box should be real time ... Zero narration"): the same pass the saved lines get.
    const parts = actedParts(
      narrateSegments(streamText, castList, seatName).filter((part) => part.text.trim() !== ''),
      describedPeople(castList, naming),
      groupModes.multi_actor === false,
    );
    return parts.length === 0 ? [{ speaker_id: null, text: streamText }] : parts;
  })();
  useEffect(() => {
    if (writing && streamParts.some((part) => part.text.trim() !== '')) lastParts.current = streamParts;
  });
  // While the round goes on (or the list hasn't caught up), the reply shows as it last stood.
  // Held only until the list changes or already lists the reply's saved line (streamHold.ts): worked out here, not set
  // from an effect.
  const stillHeld = held !== null && stillHolds(held, list.data, all) ? held : null;
  const shownParts = writingAfter !== null ? streamParts : (stillHeld?.parts ?? []);
  const shownSpeaker = writingAfter?.speakerId ?? stillHeld?.speakerId ?? null;
  // From Send on (build89's suite, The Haunted Manor and The Cult Beneath Ravensgate: the list read before the line is
  // saved took 12-13 s on a busy server, and the page looked idle, to a reader and to the test, all that while).
  const [sending, setSending] = useState(false);
  const roundRunning = sending || writing || writingAfter !== null || roundStep !== null || storyChecking > 0;

  /**
   * Screenless play (the operator, 2026-11-25: "one of my testers is functionally blind. Once the campaign starts it
   * should speak the campaign, and on the users turn it should listen and then parse, and repeat"): the loop is
   * features/speech/useScreenless (tested with fakes); here, what it speaks with, hears with, sorts with and sends.
   */
  const screenless = settings.screenless && play.isCampaign;
  const lastRoundStart = () => {
    const mine = [...branch].reverse().find((one) => one.role === 'user' || one.speaker_character_id === play.playingId);
    const at = mine === undefined ? 0 : branch.indexOf(mine) + 1;
    return branch[at]?.id ?? branch[0]?.id ?? null;
  };
  const sendSpoken = (phrase: string, items: readonly { kind: string; text: string }[]) => {
    const sorted = items as readonly VoicedItem[];
    const queued = (
      sorted.length === 0 ? [{ kind: 'do' as const, speakerId: null, targetId: null, text: phrase }] : sorted
    ).map(fromVoice);
    const names = new Map<string, string>([...castById.values()].map((one): [string, string] => [one.id, one.name]));
    const mine = queued.map((line) =>
      line.kind !== 'ooc' && line.speakerId === null && play.playingId !== null
        ? { ...line, speakerId: play.playingId }
        : line,
    );
    const story = formatLines(
      mine.filter((line) => line.kind !== 'ooc'),
      names,
    );
    const questions = mine.filter((line) => line.kind === 'ooc').map((line) => line.text);
    if (story.trim() !== '') void send(story, 'ic', [], questions);
    else for (const question of questions) void send(question, 'gm');
  };
  const { phase: heardState } = useScreenless({
    enabled: screenless,
    roundRunning,
    reading: () => autoplaying.current || speakingStore.snapshot() !== null,
    readingDone,
    say: (text, done) => speakLine(text, settings.narratorVoice, done),
    listen: listenOnce,
    sortTurn: voiceTurn,
    send: sendSpoken,
    repeat: () => {
      const from = lastRoundStart();
      if (from !== null) readThrough(from);
    },
  });
  const readProcessing = processing.mutate;
  useEffect(() => {
    localBusy.current = roundRunning;
    // A round starting reads the server's state at once, so Stop shows without waiting for the next poll.
    if (roundRunning) void readProcessing();
  }, [roundRunning, readProcessing]);
  const busy = roundRunning || processing.data?.processing === true;
  /**
   * Always a sign that someone is writing (the operator, 2026-11-24: Mira's turn ran "it just didn't give me any
   * indication it was writing"): while the conversation is processed and no streamed text shows yet, who is
   * being written, or what the server is doing (generating, formatting, deciding).
   */
  const visibleStream = shownParts.some((part) => part.text.trim() !== '');
  const writer =
    shownSpeaker === null || shownSpeaker === NARRATOR_TURN
      ? NARRATOR
      : shownSpeaker === ''
        ? TABLE.gm_name
        : (castById.get(shownSpeaker)?.name ?? 'Someone');
  const stageWords: Record<string, string> = {
    generating: `${writer} is writing`,
    formatting: 'Formatting the reply',
    saving: 'Saving the reply',
    deciding: 'Deciding',
  };
  const waitingSign =
    busy && !visibleStream && roundStep === null
      ? writingAfter !== null
        ? `${writer} is writing`
        : (stageWords[processing.data?.stage ?? ''] ?? 'Working on the story')
      : null;
  /** Stop: the whole round, here and on the server (the stream, the formatting, the decisions after it). */
  const stopAll = () => {
    roundRef.current += 1;
    reply.stop();
    setRoundStep(null);
    void client
      .post('/v1/ai_chat/turn_stop', { turn_stop: { chat_id: chat.id } })
      .catch(() => undefined)
      // The server keeps what a stopped turn had written (Konnor's play, 2026-11-25: Stop broke continuity):
      // the list is read again so the kept part shows, and the next turn follows from it.
      .finally(() => {
        void processing.mutate();
        void list.mutate();
      });
  };
  /**
   * After the narrator's turn the map follows the story, and every 6 rounds the world ticks
   * (docs/DESIGN.md, The world moves): both through the server, both quiet when nothing changed.
   */
  const rounds = useRef(0);
  /**
   * The map follows the story, then a change of place is a banner (the operator, 2026-11-21: "It got
   * the location change wrong again, it cited the old location"): the banner names where the map step
   * put the person's character, never the narrator's wording. Saved after the line as the new leaf,
   * so the round goes on from it. Returns the banner, or null.
   */
  /**
   * The AI-run combatants' turns in the VTT's initiative order (the operator, 2026-11-23: combat decisions by
   * the decision model): with `passOwn`, the person's combatant's turn passes on first; then each AI-run
   * combatant acts by combat_turn, its VTT result kept as a roll line and told by the narrator, until it's
   * someone the person runs. As the GM the person runs the NPCs and the AI the party. Undefined when no fight
   * is running; else the last line written (or `after`). One run at a time: a narration inside it that
   * checks for a fight doesn't start another.
   */
  const fighting = useRef(false);
  const aiCombatTurns = async (
    after: ChatMessage,
    passOwn: boolean,
    // The person's line as a skill check when it names none of their fight actions: the roll made and told, else null.
    skillTurn?: (line: ChatMessage) => Promise<ChatMessage | null>,
  ): Promise<ChatMessage | undefined> => {
    if (!play.isCampaign || !chat.campaign_id || fighting.current) return undefined;
    const mine = roundRef.current;
    let encounter = await during('Checking the fight', currentEncounter(chat.campaign_id));
    if (encounter === null) return undefined;
    fighting.current = true;
    try {
      const seat = play.playingId;
      const party = new Set(play.aiIds);
      // At the GM's table the AI runs the party and the bystanders, the GM every NPC on a side (combat.ts gmRuns).
      const aiRuns = (personId: string) =>
        chat.seat === 'gm'
          ? !gmRuns(
              encounter?.combatants.find((one) => one.personId === personId),
              party,
            )
          : personId !== seat;
      const now = encounter.combatants.find((one) => one.id === encounter?.currentId);
      // A fight the VTT started but whose order isn't running (no one's turn: initiative not rolled, or its
      // sides not settled) is said, and the round goes on with the story rather than stopping without a word
      // (live run, 2026-11-24: the round ended silently after the fight's dispositions).
      if (now === undefined) {
        notify(
          'The fight has not started yet',
          'The VTT has no one to act. The story goes on; start the order from the Combat panel.',
        );
        return undefined;
      }
      let parent = after;
      const campaignId: string = chat.campaign_id;
      // An attack's outcomes, the VTT's, said on the roll channel before its roll line (the operator, 2026-12-13).
      const sayStakes = async (
        from: ChatMessage,
        actor: string,
        target: string,
        stakes: AttackStakes,
        kind: string | null,
      ): Promise<ChatMessage> => {
        const stated = await append({
          chat_id: chat.id,
          parent_id: from.id,
          role: 'system',
          channel: 'roll',
          swipes: [attackStakesLine(actor, target, stakes, kind)],
        });
        setLeafId(stated.id);
        return stated;
      };
      // The seat's own turn: what its line describes, among the VTT's options, is what its character does. Undefined
      // when the turn was taken and the round goes on; else what the round returns.
      const ownTurn = async (now: Combatant): Promise<ChatMessage | undefined> => {
        if (encounter === null || now.personId === null) return parent;
        // The person's own turn: what their line describes, among the VTT's options, is what their character
        // does; the VTT rolls it (Parity's combat_turn with line_id), and the turn passes on.
        // The roll line for a turn the VTT resolved nothing for, as the narration's latest line.
        const unresolved = async (name: string, outOfReach: string | null = null): Promise<ChatMessage> => {
          const said = await append({
            chat_id: chat.id,
            parent_id: parent.id,
            role: 'system',
            channel: 'roll',
            swipes: [unresolvedLine(name, outOfReach)],
          });
          setLeafId(said.id);
          return said;
        };
        // At the GM's table the GM runs every NPC: the GM's line on an NPC's turn is that NPC's action, resolved by the
        // VTT like a player's own (run98's gm-hooks: "Mags vaults the bar with her cudgel" on Mags's turn was passed with
        // nothing resolved, and the round never came back to the party).
        const gmTurn = chat.seat === 'gm' && after.role !== 'character' && !aiRuns(now.personId);
        let own =
          (after.role === 'character' && after.speaker_character_id === now.personId) || gmTurn
            ? await during(`${now.name}'s turn`, combatTurn(chat.id, encounter.id, now.personId, after.id))
            : null;
        if (own !== null && own.reason === 'which target' && own.choices.length > 1) {
          // The line names its action but not whom (run105e, 2026-12-08: Brakka's "at the nearest of them", ten turns
          // of "matches nothing"): the GM asks, the options only the action's own targets, and the pick aims the line.
          // As the party knows them (the operator, 2026-12-04: "The target selector in action/speak shows true names not
          // present aliases"), and the pick aims the line in those words: a name no PC has learned never enters the story.
          const choices = strikeOptions(own.choices, naming);
          const picked = await new Promise<string | null>((resolve) =>
            setAsking({ prompt: `Whom does ${now.name} strike?`, options: choices, asker: 'The GM', resolve }),
          );
          if (picked !== null && picked !== '') {
            const index = after.swipe_index ?? 0;
            const swipes = after.swipes.map((old, at) => (at === index ? aimAt(old, now.name, picked) : old));
            await update(after, { swipes });
            own = await during(`${now.name}'s turn`, combatTurn(chat.id, encounter.id, now.personId, after.id));
          }
        }
        // A deed that is no fight action (slipping a ring off a finger, palming a die) is the check the roll gate asks
        // for, and it takes the turn (scen198's fennick, 2026-12-13: three sleight-of-hand lines mid-brawl, each judged
        // to need a roll, came back "matches nothing the VTT can resolve" with no roll, and the story invented each
        // outcome).
        const skilled = asksCheck(own, skillTurn !== undefined) && skillTurn !== undefined ? await skillTurn(after) : null;
        if (skilled !== null) {
          parent = skilled;
          const still = await currentEncounter(campaignId);
          encounter =
            still !== null && still.currentId === now.id ? ((await nextTurn(encounter.id)) ?? still) : (still ?? encounter);
          const checked = await during('Checking the fight', combatCheck(chat.id, parent.id, after.id));
          if (checked?.reason === 'over') return parent;
          encounter = (await currentEncounter(campaignId)) ?? encounter;
        } else if (own !== null && own.acted) {
          const names = own.targetIds.map(
            (id) => encounter?.combatants.find((one) => one.personId === id)?.name ?? castById.get(id)?.name ?? 'someone',
          );
          // What the attack could bring, as the VTT stated it before the roll, then the roll (the operator, 2026-12-13).
          if (own.stakes !== null)
            parent = await sayStakes(parent, now.name, names[0] ?? 'the target', own.stakes, own.actionKind);
          const rolled = await append({
            chat_id: chat.id,
            parent_id: parent.id,
            role: 'system',
            channel: 'roll',
            swipes: [combatLine(now.name, names, own.result, own.actionName, own.actionKind)],
          });
          setLeafId(rolled.id);
          // The GM tells their own NPC's blow: the roll line only, never the AI narrating over them.
          parent = gmTurn ? rolled : ((await narrateAfter(rolled.id)) ?? rolled);
          encounter = (await currentEncounter(campaignId)) ?? encounter;
        } else if (gmTurn) {
          // An NPC's turn the GM's line resolved nothing for (a word, a calm act): the order moves on to the party, once
          // (combat_turn passes a turn no one could act on itself, so it is passed here only if it still stands).
          const still = await currentEncounter(campaignId);
          encounter =
            still !== null && still.currentId === now.id ? ((await nextTurn(encounter.id)) ?? still) : (still ?? encounter);
          // The GM's line is still answered by the story, like a person's calm line mid-fight (run103's gm and gm-hooks:
          // "Anyone watching him: make an Insight check" on Brannoc's turn passed the turn to another NPC, and the line
          // waited two hours for an answer that never came). A telling that ends the fight ends it.
          const calm = parent.id;
          parent = (await narrateAfter(calm)) ?? parent;
          const told = await during('Checking the fight', combatCheck(chat.id, parent.id, calm));
          if (told?.reason === 'over') return parent;
          encounter = (await currentEncounter(campaignId)) ?? encounter;
        } else if (own !== null && own.reason === 'no attack') {
          // A calm line mid-fight (tending a wound, paying the landlady, a word: build96's Tavern Start had each taken
          // as an attack or "matches nothing"): the story tells it, the turn has passed, and a telling that ends the
          // fight ends it.
          const calm = parent.id;
          parent = (await narrateAfter(calm)) ?? parent;
          // The whole telling after the calm line is read, never its last saved line alone.
          const after = await during('Checking the fight', combatCheck(chat.id, parent.id, calm));
          if (after?.reason === 'over') return parent;
          encounter = (await currentEncounter(campaignId)) ?? encounter;
        } else if (
          own !== null &&
          (own.reason === 'the line describes no action' || own.reason === 'which target' || own.reason === 'out of reach')
        ) {
          notify(
            'What does your character do?',
            own.reason === 'out of reach' && own.detail !== null
              ? `Out of reach: ${own.detail}. Choose another action or a target in reach.`
              : 'Your line names none of the actions open to you in this fight.',
          );
          // The story still answers the line (live run, 2026-11-24: a fight with no legal target ended the round
          // without a word); the narrator tells what happens, the VTT's order waits for a real action. A roll line
          // says nothing was resolved, so the narration never lands the blow itself (unresolvedLine).
          const missed = await unresolved(now.name, own.reason === 'out of reach' ? own.detail : null);
          const answered = (await narrateAfter(missed.id)) ?? parent;
          // And the fight is checked: one with no foe left standing is over (run105e's the-tavern-start-pell,
          // 2026-12-08: the rivermen were down, and nine more lines each matched nothing in a fight never checked).
          if (answered.id !== missed.id) await during('Checking the fight', combatCheck(chat.id, answered.id, missed.id));
          return answered;
        } else if (own === null && after.role === 'character' && after.speaker_character_id === now.personId) {
          // The VTT refused the seat's turn (build60's live run, 2026-11-24: "This campaign's game system has no
          // rules pack yet; use a check instead"): the line is still answered, by the narrator, and the order
          // waits rather than turning over with no one having acted.
          notify('The VTT could not take that turn', 'The GM tells what happens; the fight order waits.');
          return (await narrateAfter(parent.id)) ?? parent;
        } else if (own !== null && !own.acted) {
          // Any other turn the VTT didn't act on ("no action": nothing open to them in this fight; a held turn; no
          // decision model) still answers the person's line (the build83 suite, 2026-11-27: a seat's attack in the
          // Tavern Start brawl came back "no action", the turn passed in silence and the line was never answered).
          // The server passes the turn itself when no one could act.
          notify(`${now.name} could not act in the fight`, `The VTT says: ${own.reason}. The GM tells what happens.`);
          return (await narrateAfter((await unresolved(now.name)).id)) ?? parent;
        } else encounter = (await nextTurn(encounter.id)) ?? encounter;
        return undefined;
      };
      // The AI-run combatants' turns, in order, until it's someone the person runs. With `waiting`, the person's line
      // waits for that one's turn, and each roll line says so (waitingLine), so no narration lands its move first.
      const aiTurns = async (waiting?: string) => {
        if (encounter === null) return;
        for (let step = 0; step < encounter.combatants.length && roundRef.current === mine; step += 1) {
          const turn = aiTurn(encounter, aiRuns);
          if (turn === null || turn.personId === null) break;
          const taken = await during(`${turn.name}'s turn`, combatTurn(chat.id, encounter.id, turn.personId));
          // A roll line only for what the VTT did, or a combatant who chose to hold (the operator, 2026-11-25: "Wtf was
          // that roll holds line about?"): "no action" (no one to strike) or "no decision model" was written as
          // "Corin Ashvale holds.", a turn no one took.
          if (taken !== null && (taken.acted || taken.reason === 'holds')) {
            const names = taken.targetIds.map(
              (id) => encounter?.combatants.find((one) => one.personId === id)?.name ?? castById.get(id)?.name ?? 'someone',
            );
            // The attack's outcomes, as the VTT stated them before the roll (the operator, 2026-12-13).
            if (taken.acted && taken.stakes !== null)
              parent = await sayStakes(parent, turn.name, names[0] ?? 'the target', taken.stakes, taken.actionKind);
            const rolled = await append({
              chat_id: chat.id,
              parent_id: parent.id,
              role: 'system',
              channel: 'roll',
              swipes: [
                [
                  combatLine(turn.name, names, taken.acted ? taken.result : null, taken.actionName, taken.actionKind),
                  waiting && waitingLine(waiting),
                ]
                  .filter(Boolean)
                  .join(' '),
              ],
            });
            setLeafId(rolled.id);
            // A hold has nothing to tell: its roll line stands alone (scen185's Tavern Start, 2026-12-12: each AI hold
            // was narrated, and with nothing happening the story model wrote the roll line back, "Ysolde's Rivermen
            // holds." saved as their line, 78 of 82 faults). Only what the VTT did is narrated.
            parent = taken.acted ? ((await narrateAfter(rolled.id)) ?? rolled) : rolled;
            // A fight its own telling ends (build96's Tavern Start: "The half-orc and his mates have disappeared into
            // the night", then Brannoc's next turn struck Fennick) is over: combat_check reads that narration, and the
            // VTT ends the encounter, before anyone takes another turn in it.
            // Never while the person's line waits: a fight isn't over before the move that started it is resolved
            // (run104's chaos, chat 927c5de3: the turns before Fennick's told a quiet room, read calm twice, and his
            // fight ended before his bottle was ever swung).
            if (parent.id !== rolled.id && waiting === undefined) {
              const after = await during('Checking the fight', combatCheck(chat.id, parent.id, rolled.id));
              if (after?.reason === 'over') break;
            }
          }
          // combat_turn passes the turn itself (Parity); an older server didn't, so it's passed here then.
          const after2 = await currentEncounter(campaignId);
          if (after2 === null) break;
          encounter = after2.currentId === encounter.currentId ? ((await nextTurn(encounter.id)) ?? after2) : after2;
        }
      };
      if (passOwn && now.personId !== null && !aiRuns(now.personId)) {
        const answered = await ownTurn(now);
        if (answered !== undefined) return answered;
      } else if (
        passOwn &&
        after.role === 'character' &&
        after.speaker_character_id !== null &&
        !aiRuns(after.speaker_character_id) &&
        encounter.combatants.some((one) => one.personId === after.speaker_character_id && !one.defeated)
      ) {
        // The seat's line came while another combatant has the turn (build89's suite, The Crypt of the Pale Bishop: the
        // seat changed between fight steps, so Wren's mace swing came on Jory's turn; Jory's roll was told as her swing
        // and her own was never taken). Those before the seat act first, in the VTT's order, then the line is her turn.
        await aiTurns(encounter.combatants.find((one) => one.personId === after.speaker_character_id)?.name);
        const at = encounter.combatants.find((one) => one.id === encounter?.currentId);
        if (roundRef.current === mine && at !== undefined && at.personId === after.speaker_character_id) {
          const answered = await ownTurn(at);
          if (answered !== undefined) return answered;
        }
      }
      await aiTurns();
      void globalMutate((key) => typeof key === 'string' && /encounter|combat|token|scene/.test(key));
      return parent;
    } finally {
      fighting.current = false;
    }
  };

  const followOnMap = async (leaf: string): Promise<ChatMessage | null> => {
    const mine = roundRef.current;
    const change = await during('Following the story on the map', mapStep(chat.id, leaf));
    let banner: ChatMessage | null = null;
    // The banner marks a scene change in the VTT only (a new map or level), never a move within a scene
    // (the operator, 2026-11-23); a server that doesn't say falls back to a change of place. Its subtitle
    // is where that place is, fully qualified (up to the planet or system in 40k, the region in D&D).
    // Only the VTT's scene change: a server that can't say shows none (never a guess from the story's places).
    const shows = change !== null && change.sceneChanged === true;
    // A departure or arrival the VTT couldn't make is said, so the map isn't taken to have moved.
    for (const move of change?.sceneMoves ?? [])
      if (!move.applied)
        notify(
          `${move.name} ${move.change === 'left' ? 'left' : 'arrived'} in the story`,
          'The map could not be updated: move their token by hand.',
        );
    if (roundRef.current === mine && shows && change.seatPlace !== null) {
      const within = change.seatChain.join(', ');
      banner = await append({
        chat_id: chat.id,
        generated: true,
        parent_id: leaf,
        role: 'narrator',
        channel: 'ic',
        swipes: [stored(`[location: ${change.seatPlace}${within === '' ? '' : ` | ${within}`}]`, 'ai_output')],
      });
      setLeafId(banner.id);
    }
    // A story line may start a fight (Parity's combat_check: the decision model judges; the VTT starts the
    // encounter with everyone on the scene and rolls initiative); its AI-run combatants act at once.
    if (roundRef.current === mine && play.isCampaign && !fighting.current) {
      const asked = () => combatCheck(chat.id, banner?.id ?? leaf);
      let fight = await during('Checking for a fight', asked());
      // The decision model gave nothing (busy or failed): asked once more, while this round is still current, so
      // a fight the story started isn't lost to a busy model, and a round moved past is never asked about.
      if (fight?.reason === 'no decision' && roundRef.current === mine)
        fight = await during('Checking for a fight', asked());
      if (fightRefusal(fight) !== null) notify('The fight could not start', fightRefusal(fight) ?? undefined);
      if (fight?.reason === 'no decision')
        notify(
          'Could not tell whether a fight started',
          'The decision model gave no answer. Start one from the Combat order if it did.',
        );
      if (fight?.started === true) {
        const from = banner ?? (await list.mutate())?.find((one) => one.id === leaf) ?? null;
        if (from !== null) await aiCombatTurns(from, false);
      }
    }
    rounds.current += 1;
    const arrivals =
      rounds.current % 6 === 0 ? await during('The world moves on', worldTick(chat.id, leaf, 10, 'rounds')) : [];
    // The campaign's status line (its one-liner in the campaign list) every 10 rounds.
    if (rounds.current % 10 === 0) void refreshStatusLine(chat.id, leaf);
    if (change !== null || arrivals.length > 0)
      // The map and the Context panel read the scene and its tokens: read them again.
      void globalMutate((key) => typeof key === 'string' && /scene|token/.test(key));
    return banner;
    // Quiet (the operator, 2026-11-21: "Why is it putting a title with the location on every
    // response"): the map and the Context panel show where everyone is; the story says who arrives.
  };
  /**
   * A story line checked against the game's records (the operator, 2026-11-28; features/chat/storyCheck.ts). An AI line
   * that contradicts the game (wounds, inventory, secrets, place, outcomes, tone, a person's invariants) is written once
   * more with that named, as a further telling; the person's own line is never rewritten, only noticed. The events the
   * server applied are said; the page acts on the rest: a test for the surroundings in a fight (only after the person's
   * own line, so the round goes on from its roll), the quiet player's turn, a stalled scene, a scene's end. Returns the
   * roll line it wrote, if any.
   */
  const storyRewritten = useRef(new Set<string>());
  /** A line told again beside itself → the last line of its new telling, where play goes on from. */
  const toldBeside = useRef(new Map<string, string>());
  const checkStory = async (line: ChatMessage, own: boolean): Promise<ChatMessage | null> => {
    if (!play.isCampaign) return null;
    setStoryChecking((count) => count + 1);
    try {
      return await checkStoryLine(line, own);
    } finally {
      setStoryChecking((count) => count - 1);
    }
  };
  const checkStoryLine = async (line: ChatMessage, own: boolean): Promise<ChatMessage | null> => {
    const found = await storyCheck(chat.id, line.id, rounds.current);
    if (found === null) return null;
    const who =
      line.speaker_character_id === null ? 'The GM' : (castById.get(line.speaker_character_id)?.name ?? 'A character');
    if (found.problems.length > 0) {
      if (own) notify('That line contradicts the game', storyNote(found.problems));
      else if (!storyRewritten.current.has(line.id)) {
        // Flagged, never written again on its own (the operator, 2026-12-08, qq #104: "Flag with an option to fork or
        // rewrite"; the Missing Merchant forked twice on a check's own rewrite): the person picks Rewrite (in place),
        // Fork (beside it) or Dismiss.
        storyRewritten.current.add(line.id);
        // The thing they don't carry, named by the inventory check (the operator, 2026-12-11): Add to inventory gives it.
        const item = found.problems.find((problem) => problem.item !== undefined)?.item;
        setStoryFlags((current) =>
          new Map(current).set(line.id, {
            note: `${who}: ${storyNote(found.problems)}`,
            ...(item === undefined ? {} : { item }),
          }),
        );
      }
    }
    let rolled: ChatMessage | null = null;
    for (const event of found.events) {
      if (event.check === 'pickup' && event.theft === true && event.name !== undefined)
        notify(
          `${who} took ${event.name}: it is ${event.owner ?? 'someone else'}'s`,
          event.seen === true ? `${event.owner ?? 'They'} saw it.` : 'No one saw it, yet.',
        );
      else if ((event.check === 'item_use' || event.check === 'pickup') && event.name !== undefined)
        notify(
          event.applied
            ? `${who} ${event.check === 'pickup' ? 'picked up' : 'used'} ${event.name}`
            : `${who} ${event.check === 'pickup' ? 'took' : 'used'} ${event.name}: not on the sheet`,
          event.healing !== undefined
            ? `${event.healing} hit points back.`
            : event.applied
              ? undefined
              : 'The VTT kept it as it was (only consumables are spent); narrate it, or update the inventory.',
        );
      else if (event.check === 'item_find') {
        // Something taken that the records don't hold (contract item_finds): the VTT's luck roll is a roll line in the
        // story, and the round goes on from it; what was found, or not, is said.
        if (event.roll_text !== undefined && event.roll_text !== '' && rolled === null) {
          rolled = await append({
            chat_id: chat.id,
            parent_id: line.id,
            role: 'system',
            channel: 'roll',
            swipes: [event.roll_text],
          });
          setLeafId(rolled.id);
        }
        if (event.verdict === 'absent') notify(`${who} finds nothing of the kind`, event.note);
        else if (event.verdict === 'luck' && event.lucky === false) notify(`${who} is out of luck`, event.roll_text);
        else if (event.applied && event.name !== undefined) notify(`${who} took ${event.name}`);
      } else if (event.check === 'environment' && own && rolled === null && event.id !== undefined) {
        // The surroundings used in a fight: the test it calls for, rolled by the VTT like any other.
        try {
          const test = {
            kind: 'test' as const,
            personId: event.person_id ?? line.speaker_character_id ?? '',
            name: event.id,
            difficulty: null,
            label: event.name ?? event.id,
          };
          // The stakes before the dice, as every roll (the operator's Missing Merchant feedback, 2026-12-11; scen202's
          // Investigation at the bar was rolled with none).
          const stakes = await rollStakes(chat.id, line.id, test.personId, test.label);
          const threshold = stakes !== null ? await testThreshold(test.personId, test.difficulty) : null;
          let rollParent = line.id;
          if (stakes !== null && threshold !== null) {
            const said = await append({
              chat_id: chat.id,
              parent_id: line.id,
              role: 'system',
              channel: 'roll',
              swipes: [stakesLine(who, test.label, threshold, stakes)],
            });
            setLeafId(said.id);
            rollParent = said.id;
          }
          let text = await makeRoll(test, who, setLastRoll);
          if (stakes !== null && threshold !== null) text = withOutcome(text, threshold, stakes);
          rolled = await append({
            chat_id: chat.id,
            parent_id: rollParent,
            role: 'system',
            channel: 'roll',
            swipes: [text],
          });
          setLeafId(rolled.id);
        } catch (error) {
          notify('The roll was not made', error instanceof Error ? error.message : undefined);
        }
      } else if (event.check === 'spotlight' && event.person_id !== undefined) setPicked(event.person_id);
      else if (event.check === 'stall') {
        notify('The scene is going in circles', event.nudge);
        void worldTick(chat.id, line.id, 10, 'the scene stalled');
      } else if (event.check === 'scene_end') void refreshStatusLine(chat.id, line.id);
      else if (event.check === 'clues' && event.name !== undefined) notify('A clue is out', event.name);
      else if (event.check === 'threads' && event.applied && event.name !== undefined) notify('Settled', event.name);
    }
    if (found.events.some((event) => event.applied))
      void globalMutate((key) => JSON.stringify(key ?? '').match(/chat|scene|token|person|clock|world_entity/) !== null);
    return rolled;
  };
  /**
   * A structured turn the server already split and saved (docs/DESIGN.md, Structured lines): the
   * list is read again and the last of its messages is the new leaf. Null when nothing was saved.
   */
  /** The lines a server turn saved under `parentId` that the page hadn't seen, oldest first, down their own chain. */
  const serverSavedUnder = async (
    parentId: string | null,
    known: ReadonlySet<string>,
  ): Promise<{ id: string; speaker_character_id: string | null; text: string }[]> => {
    const rows = (await list.mutate()) ?? [];
    const fresh = (one: ChatMessage) => !known.has(one.id) && one.role !== 'user' && one.generated === true;
    const chain: ChatMessage[] = [];
    let under: string | null = parentId;
    for (;;) {
      const at: string | null = under;
      const next = rows
        .filter((one) => one.parent_id === at && fresh(one))
        .sort((a, b) => a.created_at.localeCompare(b.created_at))
        .at(-1);
      if (next === undefined || chain.some((one) => one.id === next.id)) break;
      chain.push(next);
      under = next.id;
    }
    return chain.map((one) => ({
      id: one.id,
      speaker_character_id: one.speaker_character_id,
      text: one.swipes[one.swipe_index ?? 0] ?? '',
    }));
  };
  /**
   * The list read again (1 s, 2 s, 4 s, then every 16 s) until it holds `id`, a line the server said it saved: until
   * then the page can't show it, nor a line saved under it since (run100's Tavern Start: the seat's line shown alone).
   * Given up after five minutes (a line deleted since never comes).
   */
  const untilListed = async (id: string) => {
    const started = Date.now();
    for (let wait = 1000; Date.now() - started < 300_000; wait = Math.min(wait * 2, 16_000)) {
      await new Promise((resolve) => setTimeout(resolve, wait));
      const rows = (await list.mutate().catch(() => undefined)) ?? [];
      if (rows.some((one) => one.id === id)) return;
    }
  };
  const takeSaved = async (result: {
    saved?: readonly { id: string; speaker_character_id: string | null; text: string }[];
  }) => {
    const lines = result.saved ?? [];
    if (lines.length === 0) return null;
    const fresh = await list.mutate();
    const last = lines.at(-1);
    const saved = (fresh ?? []).find((one) => one.id === last?.id) ?? null;
    if (last !== undefined) {
      setLeafId(last.id);
      // The server said it saved this line: the next line goes under it even before the list has it (branch.ts nextParent),
      // and the list is read again until it does, so the page shows it (run100's Tavern Start, chat 384aeff4).
      toldSaved.current = last.id;
      if (saved === null) void untilListed(last.id);
    }
    // Lines the server saved (a structured turn, or a turn run on the server) get what a line the page
    // saves gets: the decision model's labels and the device's translation.
    for (const line of lines) {
      labelSaved(line.id);
      autoTranslate(line.id, line.text);
    }
    // Each story line the turn wrote, checked against the game (story checks): one at a time, the decision model's
    // card answers one call after another.
    // A line told again (a story check's rewrite) replaces the telling from that line on: the old telling's later lines
    // are never checked, and play goes on from the new telling, never the old one's last line (the operator's Missing
    // Merchant, chat f24fd2f9, 2026-12-08: the first of three lines was told again, the next two were still checked, and
    // the round went on under the old telling's last line, so the story forked and the new telling was left behind).
    let retold: string | undefined;
    for (const line of lines) {
      const message = (fresh ?? []).find((one) => one.id === line.id);
      if (message !== undefined && message.channel === 'ic') await checkStory(message, false);
      retold = toldBeside.current.get(line.id);
      if (retold !== undefined) break;
    }
    // Where play goes on: the round, the map and the next turn follow the new telling, never the line it replaced
    // (build94b's suite, The Red Hand Bandits, 2026-12-03: the fight's next turn was written under Dorn's replaced line,
    // the story forked under him).
    const tail = retold ?? last?.id;
    const ended = retold === undefined ? saved : (((await list.mutate()) ?? []).find((one) => one.id === retold) ?? saved);
    const banner = play.isCampaign && tail !== undefined ? await followOnMap(tail) : null;
    return banner ?? ended;
  };
  /**
   * A story reply without the model's thinking (the local RC run, 2026-11-22: a thinking model's
   * "<think>Thinking Process…", never closed, was saved and shown as the character's line): only what
   * follows the reasoning is the story; a reply that is all reasoning counts as empty.
   */
  /** A saved line with the model's thinking kept before it (shown folded; the prompt strips it). */
  const thought = (written: object, text: string): string => {
    const reasoning = Reflect.get(written, 'reasoning');
    return typeof reasoning === 'string' && reasoning.trim() !== '' ? `<think>${reasoning.trim()}</think>\n\n${text}` : text;
  };
  const storyPart = async (request: Parameters<typeof reply.write>[0]) => {
    const written = await timedWrite(request);
    if (written === null || written.saved !== undefined) return written;
    const { reasoning, reply: told } = splitReasoning(written.text);
    return { ...written, text: told, raw: written.text, reasoning };
  };
  /**
   * The lines the server saved after a parent, oldest first, the latest branch at each step: a server turn that
   * ended without the page seeing its frames (its stream gone, 404, or dropped at the end) still shows what it
   * saved (the build80 suite, 2026-11-26: the narration saved at 12:54:21, the page never read the list again
   * and showed only the seat's line).
   */
  const savedAfter = async (parentId: string | null): Promise<SavedLine[]> => {
    const fresh = [...((await list.mutate()) ?? [])].sort((a, b) => a.created_at.localeCompare(b.created_at));
    const chain: SavedLine[] = [];
    let at = parentId;
    for (;;) {
      const next = fresh.filter((one) => one.parent_id === at).at(-1);
      if (next === undefined || chain.length > 200) return chain;
      chain.push({
        id: next.id,
        role: next.role === 'character' ? 'character' : 'narrator',
        speaker_character_id: next.speaker_character_id ?? null,
        text: next.swipes[next.swipe_index ?? 0] ?? '',
      });
      at = next.id;
    }
  };
  const storyWrite = async (request: Parameters<typeof reply.write>[0]) => {
    let result = await storyPart(request);
    if (result === null || (result.saved === undefined && result.text.trim() === '' && !result.stopped)) {
      const saved = await savedAfter(request.leaf_id);
      if (saved.length > 0) {
        const empty: NonNullable<typeof result> = { text: '', dropped: 0, stopped: false, seconds: 0 };
        return { ...(result ?? empty), saved };
      }
      // A turn that failed and saved nothing is asked for once more (run101's maelis, chat 8ba28ee9, 07:12:56: the
      // model refused one narration at once, "No reply" showed for a moment, and the table waited two hours). A stop
      // is never null, so a turn the person stopped is not asked again.
      if (result === null) result = await storyPart(request);
    }
    if (result === null) return null;
    // The server split, checked and saved it: nothing to redo here.
    if (result.saved !== undefined) return result;
    // No answer is written again on its own, so none carries a replaced original (the 2026-11-22 revision icon stays
    // for the lines that have one).
    const revision: Revision | null = null;
    // A turn that rolled dice or settled a test itself (the live prod test, 2026-11-23: "Tam Quickfoot rolls
    // Initiative: [roll=1d20+6]"): mechanics are the VTT's, never the model's, so it is flagged.
    // Nothing the model wrote is discarded or written again on its own (the operator, 2026-12-13: "No content should
    // every be auto discarded. It should prompt the user like the story deviance"): what a check finds is flagged on
    // the saved line, and the person picks Rewrite, Fork or Dismiss (StoryFlag).
    const seat = play.playingId === null ? '' : (castById.get(play.playingId)?.name ?? '');
    let found: OutputFlag[] | null = null;
    if (result.mechanicsProblem !== undefined) found = withFlag(found, 'rolled_dice', [result.mechanicsProblem], seat);
    // A reply that spoke to the table instead of telling the story (the server's story voice check; the operator's
    // Missing Merchant, 2026-12-13: "I'm sorry, I need to stop there ...") is flagged, never saved as plain story.
    if (result.voiceProblem !== undefined) found = withFlag(found, 'stepped_out', [result.text], seat);
    // An empty answer (a soft refusal, a stream that ended with nothing) never vanishes silently
    // (the operator, 2026-11-21: "I also didn't get a response"): one more try, then a notice.
    if (completeText(result.text).trim() === '') {
      const again = await storyPart({ ...request, forbid: { names: [], span: '' } });
      if (again !== null) result = again;
    }
    // A replay of what was just told (the model copying its last round; the operator's 23:19 transcript) is flagged.
    // The whole story so far: replayOf keeps its own window (the last 6000 characters).
    const recentStory = branch
      .filter((message) => message.channel === 'ic')
      .map((message) => message.swipes[message.swipe_index ?? 0] ?? '');
    // What the turn was told that is no one's to say, restated at any length (run100's chaos-corin, chat c4db49d3:
    // "Sister Maelis Varn _Sister Maelis Varn holds._" after the VTT's own "Sister Maelis Varn holds."): the VTT's
    // results and each person's line in the cast (the server's told_lines).
    const told = [
      ...branch
        .filter((message) => message.channel === 'roll')
        .map((message) => message.swipes[message.swipe_index ?? 0] ?? ''),
      ...(cast.data ?? []).map((character) => oneLine(character.description ?? '')),
      // And each one's description whole (scen188, 2026-12-12: the rivermen's, stat block and all, saved as narration).
      ...(cast.data ?? []).map((character) => (character.description ?? '').split(/\s+/u).join(' ')),
    ].filter((line) => line.trim() !== '');
    const replayed = replayOf(result.text, recentStory, told);
    if (replayed !== null) found = withFlag(found, 'retold', [replayed.span], seat);
    const broke = metaBreak(result.text);
    if (broke !== null) found = withFlag(found, 'stepped_out', [broke.span], seat);
    // Kept as written (the operator, 2026-12-13): what a narration has the person's character do by choice, say, think
    // or feel is flagged from there on, never cut; a reply that stops mid-sentence is flagged, never trimmed; its dashes
    // are its own.
    if (request.mode === 'narrate') found = withFlag(found, 'seat_acted', seatSpans(result.text, seat), seat);
    const whole = result.text.trim();
    const ended = completeText(whole);
    if (whole !== '' && ended !== whole) found = withFlag(found, 'unfinished', [whole.slice(ended.length)], seat);
    // A roll it settled itself in the text (run100's chaos-corin, chat c4db49d3: "(rolled 7): miss.") is flagged.
    found = withFlag(found, 'rolled_dice', inventedRolls(whole), seat);
    if (whole.trim() === '') {
      notify(
        'The model gave no reply',
        'It answered with nothing twice: often a refusal under the chat’s content rating. Try again, or rephrase.',
      );
      return null;
    }
    // Canon: an AI line is checked and its notice shown; it is never rewritten for it (the operator,
    // 2026-11-22: "disable the auto rewrites of canon violations. It's a canon violation because of what I
    // did. If I want a rewrite I will trigger one").
    const speakerName =
      request.speaker_id === null || request.speaker_id === undefined
        ? 'The GM'
        : (castById.get(request.speaker_id)?.name ?? 'A character');
    const notice = chat.canon_checks !== false ? await checkLine(whole, speakerName).catch(() => null) : null;
    // A person's invariant crossed (the canon fact "X never crosses: ..."; the operator, 2026-11-28) is flagged with the
    // broken limit named, for the person to rewrite (the operator, 2026-12-13: nothing is discarded on its own).
    if (notice !== null && notice.level !== 'none' && /never crosses/i.test(notice.fact ?? ''))
      found = withFlag(found, 'invariant', [`${notice.fact ?? ''}. ${notice.reason}`], seat);
    const flags = found;
    const flag = flags === null ? undefined : flags.map((one) => one.note).join(' ');
    if (notice !== null && notice.level !== 'none') return { ...result, text: whole, canon: notice, revision, flag, flags };
    return { ...result, text: whole, canon: null as CanonNoticeValue | null, revision, flag, flags };
  };
  const noteCost = (id: string, written: { text: string; seconds: number }) =>
    setReplyCost((current) => new Map(current).set(id, replyStats(written.text, written.seconds)));

  /** The narrator (A20): the GM tells what happens next, as a narrator turn in the story. */
  const narrate = async () => {
    if (chat.paused) {
      notify('The game is paused', 'Resume to go on with the story.');
      return;
    }
    await narrateAfter(leaf);
  };

  /** The GM's narration after `parentId`, kept as a narrator turn; null when nothing was written. */
  const narrateAfter = async (parentId: string | null, wide = false): Promise<ChatMessage | null> => {
    setWritingAfter({ parentId, speakerId: NARRATOR_TURN });
    const known = new Set((list.data ?? []).map((one) => one.id));
    const result = await storyWrite({
      chat_id: chat.id,
      leaf_id: parentId,
      speaker_id: null,
      mode: 'narrate',
      structured: STRUCTURED_TURNS,
      // Wide: the narrator may give the party and the people present their moments (no decision came).
      ...(wide ? { narrate_wide: true } : {}),
    });
    setWritingAfter(null);
    if (result?.saved !== undefined) return takeSaved(result);
    let unkept: string | undefined;
    // A server turn saves its own lines: when their "saved" frame never reached the page (run99's described: the
    // narration after Brannoc's roll saved, the page still on the roll, Garrow's next line forked beside it), the lines it
    // saved under this parent are found and followed, never saved a second time.
    // The server keeps every reply it writes, flagged (contract output_flags), a dice or voice fault included.
    if (result?.onServer === true) {
      const found = await serverSavedUnder(parentId, known);
      if (found.length > 0) return takeSaved({ saved: found });
      // Written but not found saved (its save failed): saved here and flagged, never dropped (the operator,
      // 2026-12-13: "No content should every be auto discarded").
      if (result.stopped || result.text.trim() === '') return null;
      unkept = 'The server did not save this narration.';
    }
    if (result === null || result.text.trim() === '') return null;
    // The narrator may give other characters a moment in their own voice, as interludes (the
    // operator, 2026-11-21): each part is saved as its own line, credited to whoever speaks it. The
    // person's own character is never voiced; their name ends the narration there.
    const seatName = play.playingId === null ? '' : (castById.get(play.playingId)?.name ?? '');
    // The reformat model's runs when it sorted the prose, else each person's action in it their action line, the party
    // seeing whom they don't know by name as described (lib/saveTurn.ts, as the lite server will save a turn).
    const parts = narrationParts(result, voicedCast, seatName, naming, groupModes.multi_actor === false);
    // A line is saved only as someone in the chat's cast (the server refuses anyone else: the hand-piloted run's 422).
    // Read the chat afresh: within a round the one this page holds is already stale (the run's 412).
    const freshChat = async () => chatSchema.parse(Reflect.get(Object(await client.get(`/v1/chat/${chat.id}`)), 'chat'));
    let saved: ChatMessage | null = await saveParts<ChatMessage>(parts, result.text, parentId, chat.character_ids, {
      castNow: async () => (await freshChat()).character_ids,
      addToCast: async (missing) => {
        const fresh = await freshChat();
        const adding = missing.filter((id) => !fresh.character_ids.includes(id));
        if (adding.length > 0) await updateChat(fresh, { character_ids: [...fresh.character_ids, ...adding] });
      },
      ensurePerson: (named, text) => ensurePerson(chat.id, named, text),
      // The new person joins the cast: read the cast again for their name.
      onNewPerson: () =>
        void globalMutate((key) => JSON.stringify(key ?? '').match(/person|cast|world_entity|chat/) !== null),
      append: async (part, parent, index) => {
        const line: ChatMessage = await append({
          chat_id: chat.id,
          generated: true,
          parent_id: parent,
          ...(part.speaker_id === null
            ? { role: 'narrator' as const }
            : { role: 'character' as const, speaker_character_id: part.speaker_id }),
          channel: 'ic',
          // The model's thinking rides with the first line, folded when shown, never read back as story.
          swipes: [index === 0 ? thought(result, stored(part.text, 'ai_output')) : stored(part.text, 'ai_output')],
          // The first line of a rewritten narration carries what it replaced, and what the checks found.
          revision: index === 0 ? ((Reflect.get(result, 'revision') as Revision | null | undefined) ?? null) : null,
          flags: merged(
            [
              index === 0 ? ((Reflect.get(result, 'flags') as OutputFlag[] | null | undefined) ?? null) : null,
              index === 0 ? withFlag(null, 'invariant', unkept === undefined ? [] : [unkept]) : null,
              partFlags(part.text, seatName),
            ],
            seatName,
          ),
        });
        labelSaved(line.id);
        if (index === 0) noteCost(line.id, result);
        autoTranslate(line.id, line.swipes[0] ?? '');
        return line;
      },
    });
    if (saved !== null) {
      setLeafId(saved.id);
      flagLine(
        saved.id,
        'The GM',
        [unkept, Reflect.get(result, 'flag') as string | undefined].filter((one) => one !== undefined).join(' ') ||
          undefined,
      );
      const narrationCanon = Reflect.get(result, 'canon') as CanonNoticeValue | null | undefined;
      if (narrationCanon) {
        const noted = saved.id;
        setCanonNotices((current) => new Map(current).set(noted, narrationCanon));
      }
      const banner = play.isCampaign ? await followOnMap(saved.id) : null;
      if (banner !== null) saved = banner;
    }
    return saved;
  }; // A campaign whose records say nothing of how it starts opens with the narrator's own opening (the
  // operator, 2026-11-22, of a cross-reference shown as the opening: "Completely unacceptable"): the
  // start screen asks for it once (?open=1), after the location banner.
  const opened = useRef(false);
  // Asked for (?open=1), or a campaign chat that holds only its banner: a start's opening is written when the chat
  // opens, so a reload or a reopened link finishes it (the operator, 2026-11-25: "That half creation is a fucking
  // problem").
  const onlyBanner =
    play.isCampaign && branch.length === 1 && (branch[0]?.swipes[branch[0].swipe_index ?? 0] ?? '').startsWith('[location:');
  const openWanted = params.get('open') === '1' || onlyBanner;
  useEffect(() => {
    if (!openWanted || opened.current || list.data === undefined || branch.length !== 1 || writing) return;
    opened.current = true;
    router.replace(`/play/${chat.id}`);
    void narrateAfter(branch[0]?.id ?? null);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [openWanted, list.data, branch.length, writing]);

  /**
   * What follows the person's story line. A plain chat (no seat): one reply. At a table (the seat):
   * the round, as features/chat/seat decides it: the party members who speak up, each after the
   * last, then the AI GM's narration when the person sits as a player.
   */
  const playRound = (start: ChatMessage, path: readonly ChatMessage[]) => afterRound(playRoundSteps(start, path));
  const playRoundSteps = async (start: ChatMessage, path: readonly ChatMessage[]) => {
    const mine = roundRef.current;
    const superseded = () => roundRef.current !== mine;
    if (chat.seat === null) {
      await replyAfter(start.id, path);
      return;
    }
    // The decision model runs the table (the operator, 2026-11-21): after each line it picks who
    // speaks next, the AI GM interjecting, or a pause for the person, by their seat. Undecided (no
    // decide model, or no usable answer) falls back to the order below.
    if (groupModes.order === 'decide') {
      const aiIds = new Set(play.isCampaign ? play.aiIds : chat.character_ids);
      let current = [...path];
      let parent: ChatMessage = start;
      // After a character's line, the decision model decides whether a roll is called for; the VTT
      // rolls it, the result is a roll line, and the narrator narrates it (never changing it).
      // The person's own turn always gets the narrator's account of what happens (the operator,
      // 2026-11-21: "no required narrator description"), rolled for or not.
      const rollAfter = async (
        line: ChatMessage,
        narrateAnyway = false,
        // The roll already asked for, alongside the GM's question (one wait, not two).
        prefetched?: Promise<Awaited<ReturnType<typeof decideRoll>>>,
      ): Promise<boolean> => {
        const actor = line.speaker_character_id;
        if (line.role !== 'character' || actor === null) return true;
        const roll = await during('Deciding whether this needs a roll', prefetched ?? decideRoll(chat.id, line.id, actor));
        if (roll === null) {
          if (!narrateAnyway) return true;
          const told = await narrateAfter(line.id);
          if (told === null) return false;
          parent = told;
          current = [...current, told];
          return true;
        }
        let text: string;
        const who = castById.get(actor)?.name ?? 'The character';
        let made: unknown = null;
        // What the roll is for and what each way it falls brings, said before the dice (the operator's Missing Merchant
        // feedback, 2026-12-11: "The outcomes must be stated before the roll, then acted on"): the goal and outcomes
        // the summary model's, the DC the VTT's. Without them the roll is told as before.
        const stakes =
          roll.kind === 'test' ? await during('Setting the stakes', rollStakes(chat.id, line.id, actor, roll.label)) : null;
        if (superseded()) return false;
        const threshold =
          stakes !== null && roll.kind === 'test' ? await testThreshold(roll.personId, roll.difficulty) : null;
        let rollParent = line.id;
        if (stakes !== null && threshold !== null) {
          const said = await append({
            chat_id: chat.id,
            parent_id: line.id,
            role: 'system',
            channel: 'roll',
            swipes: [stakesLine(who, roll.label, threshold, stakes)],
          });
          setLeafId(said.id);
          current = [...current, said];
          rollParent = said.id;
        }
        try {
          text = await makeRoll(roll, who, (answer) => {
            made = answer;
            setLastRoll(answer);
          });
        } catch (error) {
          notify('The roll was not made', error instanceof Error ? error.message : undefined);
          return true;
        }
        if (superseded()) return false;
        text = (await offerInspiration(roll, actor, who, made)) ?? text;
        if (superseded()) return false;
        // The outcome stated before the dice, as it came: the narrator tells that one (roll_told).
        if (stakes !== null && threshold !== null) text = withOutcome(text, threshold, stakes);
        const rolled = await append({
          chat_id: chat.id,
          parent_id: rollParent,
          role: 'system',
          channel: 'roll',
          swipes: [text],
        });
        setLeafId(rolled.id);
        current = [...current, rolled];
        const told = await narrateAfter(rolled.id);
        if (told === null) {
          parent = rolled;
          return false;
        }
        parent = told;
        current = [...current, told];
        return true;
      };
      // The GM asks when the person's line is truly ambiguous (which one they punch); the pick
      // rewrites their line before anything reads it.
      // The GM's question and the roll are asked at once (each makes no model call when nothing
      // applies); a question's answer changes the line, so its roll is asked again after.
      const rollAsked =
        start.role === 'character' && start.speaker_character_id !== null
          ? decideRoll(chat.id, start.id, start.speaker_character_id)
          : undefined;
      // A figure the line approaches who isn't a person yet (the barkeeper) is authored first.
      const npcAsked = play.isCampaign ? npcNeeded(chat.id, start.id) : Promise.resolve(null);
      const question = play.isCampaign ? await during('Reading your line', clarify(chat.id, start.id)) : null;
      if (question !== null) {
        // A line that names one of the choices settles it without asking (the operator, 2026-11-22: "How
        // was this ambiguous?" of "Stares at the barkeep" with The Barkeep among the choices).
        const named = question.options.filter((one) => namesIn(start.swipes[start.swipe_index ?? 0] ?? '', one.label));
        const picked =
          named.length === 1
            ? (named[0]?.label ?? null)
            : await new Promise<string | null>((resolve) =>
                setAsking({
                  prompt: question.question,
                  options: question.options.map((one) => one.label),
                  asker: 'The GM',
                  other: true,
                  resolve,
                }),
              );
        // A typed answer (something else: the hearth) is aimed at as written.
        const chosen =
          question.options.find((one) => one.label === picked) ??
          (picked !== null && picked !== '' ? { label: picked } : undefined);
        if (chosen !== undefined) {
          // The pick names the target: each of the person's actions that named none is aimed at it.
          const seatName = play.playingId === null ? '' : (castById.get(play.playingId)?.name ?? '');
          const index = start.swipe_index ?? 0;
          const aimed = aimAt(start.swipes[index] ?? '', seatName, chosen.label);
          const swipes = start.swipes.map((old, at) => (at === index ? aimed : old));
          await update(start, { swipes });
          current = current.map((one) => (one.id === start.id ? { ...one, swipes } : one));
        }
      }
      const met = await during('Checking who you meet', npcAsked);
      if (met !== null && 'matched' in met)
        // One of the campaign's people, met: the server put them in the cast beside the seat.
        await globalMutate((key) => JSON.stringify(key ?? '').match(/person|cast|world_entity|chat|token/) !== null);
      const npc = met !== null && !('matched' in met) ? met : null;
      if (npc !== null) {
        setAuthoring({ name: npc.name, step: { label: `Authoring new NPC (${npc.name})`, done: 0, total: 1 } });
        const made = await authorNpc(chat.id, start.id, npc, (step) => setAuthoring({ name: npc.name, step }));
        setAuthoring(null);
        if (made === null) notify(`${npc.name} was not authored`, 'The story goes on without them.');
        // They join the cast (the server adds them to the chat): read the cast and the chat again.
        else await globalMutate((key) => JSON.stringify(key ?? '').match(/person|cast|world_entity|chat/) !== null);
      }
      if (superseded()) return;
      // The person's line checked against the game (story checks): an item spent or picked up, the surroundings used in
      // a fight (its test rolled here, and the round goes on from the roll), a clue, an objective settled.
      const checked =
        start.channel === 'ic' ? await during('Checking the line against the game', checkStory(start, true)) : null;
      if (checked !== null) {
        parent = checked;
        current = [...current, checked];
      }
      if (superseded()) return;
      let fightStarted = false;
      if (play.isCampaign && chat.campaign_id) {
        // The GM's own line can bring someone onto the scene (Old Hesk poles his ferry to the bank): the map
        // follows it before anyone is picked, so whoever it names is present and may answer this round
        // (Parity, 2026-11-23: map_step's scene step places a named NPC who has arrived).
        if (chat.seat === 'gm') {
          const arrived = await during('Following the story on the map', mapStep(chat.id, start.id));
          if (arrived !== null)
            await globalMutate((key) => JSON.stringify(key ?? '').match(/scene|token|person|cast|chat/) !== null);
        }
        if (superseded()) return;
        // Whether the line starts a fight is settled before anyone answers it, so an attack is resolved by the
        // VTT's order, never by the narrator (live test, 2026-11-23: the narrator wrote "the blade bites deep"
        // while the fight check waited). A check the decision model couldn't answer is asked once more.
        let fight = await during('Checking for a fight', combatCheck(chat.id, start.id));
        if (fight?.reason === 'no decision' && !superseded())
          fight = await during('Checking for a fight', combatCheck(chat.id, start.id));
        if (superseded()) return;
        // A fight running already (combat_check's "already") is one too: the line is the seat's turn in the VTT's order,
        // never a skill roll first (the scenario suite, 2026-11-25: an arrow loosed at the bugbear mid-fight was rolled
        // as Perception, then taken as the VTT's turn).
        if (fight?.started === true || fight?.reason === 'already') fightStarted = true;
        // A fight the story ended (combat_check's "over": fled, surrendered, beaten or left behind) is ended in the VTT;
        // its order and tokens are read again, and this line's roll is asked as outside a fight.
        if (fight?.reason === 'over')
          void globalMutate((key) => typeof key === 'string' && /encounter|combat|token|scene/.test(key));
        if (fightRefusal(fight) !== null) notify('The fight could not start', fightRefusal(fight) ?? undefined);
        if (fight?.reason === 'no decision')
          notify(
            'Could not tell whether a fight started',
            'The decision model gave no answer. Start one from the Combat order if it did.',
          );
      }
      // The GM calling for a check ("Anyone watching him: make an Insight check", build96's Tavern Start, the GM seat):
      // each of the AI party is asked whether the call is theirs, and rolls it; the GM tells what comes of it.
      if (
        !fightStarted &&
        chat.seat === 'gm' &&
        start.role === 'narrator' &&
        /\b(?:check|roll|save|saving throw)\b/iu.test(start.swipes[start.swipe_index] ?? '')
      ) {
        for (const member of play.aiIds) {
          if (superseded()) return;
          const roll = await during('Deciding who rolls', decideRoll(chat.id, start.id, member));
          if (roll === null) continue;
          const who = castById.get(member)?.name ?? 'The character';
          let text: string;
          // The stakes before the dice here too (the operator's Missing Merchant feedback, 2026-12-11).
          const stakes =
            roll.kind === 'test'
              ? await during('Setting the stakes', rollStakes(chat.id, parent.id, member, roll.label))
              : null;
          if (superseded()) return;
          const threshold =
            stakes !== null && roll.kind === 'test' ? await testThreshold(roll.personId, roll.difficulty) : null;
          if (stakes !== null && threshold !== null) {
            const said = await append({
              chat_id: chat.id,
              parent_id: parent.id,
              role: 'system',
              channel: 'roll',
              swipes: [stakesLine(who, roll.label, threshold, stakes)],
            });
            setLeafId(said.id);
            parent = said;
            current = [...current, said];
          }
          try {
            text = await makeRoll(roll, who, (answer) => setLastRoll(answer));
          } catch (error) {
            notify('The roll was not made', error instanceof Error ? error.message : undefined);
            continue;
          }
          if (superseded()) return;
          if (stakes !== null && threshold !== null) text = withOutcome(text, threshold, stakes);
          const rolled = await append({
            chat_id: chat.id,
            parent_id: parent.id,
            role: 'system',
            channel: 'roll',
            swipes: [text],
          });
          setLeafId(rolled.id);
          parent = rolled;
          current = [...current, rolled];
        }
      }
      // A fight runs its own rolls in the VTT's order; outside one, the line's roll is asked as before.
      if (!fightStarted && !(await rollAfter(start, true, question === null ? rollAsked : undefined))) return;
      // In a fight the VTT's initiative order runs the round (aiCombatTurns): the person's turn passes on,
      // then the AI-run combatants act, until it's the person's character again.
      if (play.isCampaign && chat.campaign_id) {
        const fought = await aiCombatTurns(parent, true, async (line) => {
          const before = parent.id;
          const rolled = await rollAfter(line, false, question === null ? rollAsked : undefined);
          return rolled && parent.id !== before ? parent : null;
        });
        // A fight that wrote nothing (no one could act: the build83 suite's Tavern Start brawl, every combatant "no
        // action") hasn't answered the line, so the story round below does.
        if (fought !== undefined && fought.id !== parent.id) return;
      }
      let undecided = false;
      // Turns in a row whose reply was not kept (the model rolled dice itself, retold the story, or wrote nothing).
      let dropped = 0;
      for (let step = 0; step < DECIDE_ROUND_LIMIT; step += 1) {
        if (superseded()) return;
        // The decision model gets three tries when it chokes (the operator, 2026-11-22).
        let next = await during('Deciding who acts next', decideNextTurn(chat.id, parent.id));
        for (let attempt = 1; attempt < DECIDE_TRIES && !next.decided && !superseded(); attempt += 1)
          next = await during('Deciding who acts next', decideNextTurn(chat.id, parent.id));
        if (superseded()) return;
        if (!next.decided) {
          undecided = true;
          break;
        }
        // Someone the story brought onto the scene (Old Hesk, placed by the map step) whom the decision model
        // picks joins the chat's cast and speaks, never a pick quietly dropped (live test, 2026-11-24). Never
        // the person's own seat.
        // Never as the GM's table: the person runs the NPCs there and the AI only the party (build96's Tavern Start,
        // the GM seat: Brannoc joined as an AI voice and read the scenario's GM briefing out as his lines).
        if (
          play.isCampaign &&
          chat.seat !== 'gm' &&
          next.kind === 'character' &&
          next.character_id !== null &&
          !aiIds.has(next.character_id) &&
          next.character_id !== play.playingId &&
          castById.has(next.character_id)
        ) {
          const joining = next.character_id;
          const fresh = chatSchema.parse(Reflect.get(Object(await client.get(`/v1/chat/${chat.id}`)), 'chat'));
          if (!fresh.character_ids.includes(joining))
            await updateChat(fresh, { character_ids: [...fresh.character_ids, joining] });
          aiIds.add(joining);
        }
        const usable = next.kind === 'character' && next.character_id !== null && aiIds.has(next.character_id);
        // The person's own line always gets an answer: a pause (or a pick outside the AI party)
        // straight after it becomes the AI GM's narration. Later in the round, it ends the round. When the
        // person is the GM there is no AI GM to speak over them (the decide contract: the AI GM never
        // interjects then): a pause is their turn, and the round ends (live test on prod, 2026-11-23).
        if (!usable && (next.kind !== 'gm' || chat.seat === 'gm')) {
          if (parent !== start || chat.seat === 'gm') return;
        }
        const saved =
          usable && next.character_id !== null
            ? await replyAfter(parent.id, current, next.character_id)
            : await narrateAfter(parent.id);
        // A turn whose reply was not kept is picked again, never the end of the round (the operator's Missing Merchant,
        // 2026-12-13: "Mira started typing then stopped and now it's one response again": the GM's interjection was
        // only an invented roll, dropped, and the round ended after one reply). A stop ends it; two drops running end
        // it too, said by each drop's own notice.
        if (saved === null) {
          if (superseded()) return;
          dropped += 1;
          if (dropped >= DROPPED_TURNS_LIMIT) return;
          continue;
        }
        dropped = 0;
        parent = saved;
        current = [...current, saved];
        if (!(await rollAfter(saved))) return;
        // A question put to the person ends the round: it's theirs to answer (the scenario suite, 2026-11-25).
        const seatName = play.playingId === null ? null : (castById.get(play.playingId)?.name ?? persona?.name ?? null);
        const said = saved.swipes[saved.swipe_index ?? 0] ?? '';
        const by = saved.speaker_character_id === null ? '' : (castById.get(saved.speaker_character_id)?.name ?? '');
        if (asksSeat(said, by, seatName)) return;
      }
      if (!undecided) return;
      // Still no pick after three tries: the narrator carries the moment, prompted wide enough to give the
      // party and the people present their reactions (the operator, 2026-11-22: "then fall back to the
      // narrator being prompted wider to allow it to fill in"), never the person's own character.
      if (superseded()) return;
      await narrateAfter(parent.id, true);
      return;
    }
    const turns = roundTurns({
      seat: chat.seat,
      // In a campaign, the AI plays the party less the character the person plays.
      characterIds: play.isCampaign ? play.aiIds : chat.character_ids,
      branch: path,
      muted: chat.muted_ids,
      names: castNames,
      talkativeness: castTalk,
    });
    let current = [...path];
    let parent: ChatMessage = start;
    for (const turn of turns) {
      if (superseded()) return;
      const saved = turn === GM_TURN ? await narrateAfter(parent.id) : await replyAfter(parent.id, current, turn);
      // A turn that wrote nothing (stopped, or failed) ends the round there.
      if (saved === null) return;
      parent = saved;
      current = [...current, saved];
    }
  };

  /** A picture of the scene so far (A30), kept in the chat as a system line: never in the story. */
  const [drawing, setDrawing] = useState(false);
  const drawScene = async () => {
    setDrawing(true);
    try {
      const drawn = await pictureOfScene(chat.id, leaf);
      const saved = await append({
        chat_id: chat.id,
        generated: true,
        parent_id: leaf,
        role: 'system',
        channel: 'system',
        swipes: [PICTURE.caption],
        images: [drawn.image],
      });
      setLeafId(saved.id);
    } catch (error) {
      notify('No picture', error instanceof Error ? error.message : undefined);
    } finally {
      setDrawing(false);
    }
  };

  /** The table GM's answer to a question on the `gm` channel (A11, A20): out of character, never in the story. */
  const askGm = async (question: ChatMessage) => {
    setWritingAfter({ parentId: question.id, speakerId: '' });
    const ask = { chat_id: chat.id, leaf_id: question.id, speaker_id: null, mode: 'table' as const };
    const result = await timedWrite(ask);
    // An answer in an NPC's voice or as an assistant (prod b93b668e: "Sergeant Horvec: …", "Understood. I'll pause
    // here…") stands as written and is flagged table_voice, for the person to rewrite, fork or dismiss (the operator,
    // 2026-12-13: nothing is discarded or asked again on its own).
    setWritingAfter(null);
    // Never nothing back (the operator, 2026-11-22: "Do out of game messages not trigger an out of game GM
    // response? Wtf? I got nothing back"): a refused or empty answer says so.
    if (result === null || result.text.trim() === '') {
      notify('The GM didn’t answer', 'The question is kept; ask again in a moment.');
      return;
    }
    // A server turn saved the answer itself (on the gm channel): that line is the answer, never a second copy (the
    // operator's chat, 2026-11-25: the GM's answer stood as a narrator's story line, and a stray "I" beside it).
    if (result.saved !== undefined) {
      const kept = await takeSaved(result);
      if (kept !== null) noteCost(kept.id, result);
      return;
    }
    const saved = await append({
      chat_id: chat.id,
      generated: true,
      parent_id: question.id,
      role: 'narrator',
      channel: 'gm',
      swipes: [result.text.trim()],
      flags: withFlag(null, 'table_voice', result.voiceProblem === undefined ? [] : [result.text.trim()]),
    });
    setLeafId(saved.id);
    flagLine(saved.id, 'The GM', saved.flags?.map((one) => one.note).join(' '));
    noteCost(saved.id, result);
  };

  /** A VTT roll's result, on the `roll` channel: a mechanical fact the story reads. */
  const addRoll = async (line: string) => {
    const saved = await append({ chat_id: chat.id, parent_id: leaf, role: 'system', channel: 'roll', swipes: [line] });
    setLeafId(saved.id);
  };

  const send = async (text: string, channel: ComposerChannel, images: string[] = [], questions: readonly string[] = []) => {
    // A campaign chat's line is its seat's: never sent before the play state is read, or it would be saved
    // as no one's (the combat integration run, 2026-11-23: a line sent just after the page opened).
    if (chat.campaign_id && !play.loaded) {
      notify('One moment', 'The campaign is still loading; send again.');
      return;
    }
    setSending(true);
    try {
      await sendNow(text, channel, images, questions);
    } finally {
      setSending(false);
    }
  };
  const sendNow = async (text: string, channel: ComposerChannel, images: string[], questions: readonly string[]) => {
    if (channel === 'ic') {
      // A new round: the one under way stops, and what it still writes is dropped.
      roundRef.current += 1;
      if (writing) reply.stop();
    }
    // Under the newest line, as the list stands now: a line the server saved since the page last read the list (a turn
    // still writing as the person sent, a world event) is followed, never forked beside (build85's suite, 2026-11-28:
    // four of The Missing Merchant's seat lines went in under the line before an NPC's just-saved one).
    // A line a server turn said it saved is the parent even while the list lacks it (branch.ts nextParent).
    let parent = leaf;
    let path: readonly ChatMessage[] = branch;
    const told = toldSaved.current !== null && toldSaved.current === leafNow.current ? toldSaved.current : null;
    if (leaf !== null || told !== null) {
      const fresh = [...((await list.mutate()) ?? [])].sort((a, b) => a.created_at.localeCompare(b.created_at));
      const next = nextParent(fresh, leaf, told);
      if (next !== leaf && next !== null) {
        parent = next;
        // Its path when the list has it; else the shown branch, the told line's own text being the server's.
        path = fresh.some((one) => one.id === next) ? branchTo(fresh, next) : branch;
      }
    }
    toldSaved.current = null;
    const saved = await append({
      chat_id: chat.id,
      parent_id: parent,
      // In the GM's seat, the person's story line is the GM's narration; the AI party reads it so.
      // In a character's seat (a campaign), it is that character's line: shown and read as theirs.
      ...(channel === 'ic' && play.isCampaign && play.playingId !== null
        ? { role: 'character' as const, speaker_character_id: play.playingId }
        : { role: chat.seat === 'gm' && channel === 'ic' ? ('narrator' as const) : ('user' as const) }),
      channel,
      swipes: [channel === 'ic' ? stored(text, 'user_input') : text],
      images,
    });
    setLeafId(saved.id);
    if (channel === 'gm') await askGm(saved);
    // Paused (A25): the story waits; the line is kept for when the table resumes.
    else if (channel === 'ic' && !chat.paused) {
      await playRound(saved, [...path, saved]);
      inspireAfter(saved);
    }
    // A turn is one turn (the operator, 2026-11-25: "these are one turn the same as speech and action"): what the
    // person asked the GM out of game, sent with their story line, follows that line's round in the same chain and is
    // answered there, never a second turn of its own beside it.
    for (const question of questions) {
      const asked = await append({ chat_id: chat.id, parent_id: saved.id, role: 'user', channel: 'gm', swipes: [question] });
      setLeafId(asked.id);
      await askGm(asked);
    }
  };
  // The map's right-click menu and the right-hand panel act for the seat: each choice is the seat's do line, sent the
  // way a typed one is (the operator, 2026-11-26: "Right click interact in the vtt should trigger action lines in
  // the chat as if typed").
  useEffect(() => {
    actRef.current = (line, targetId) => {
      if (play.playingId === null) return;
      const names = new Map<string, string>([...castById.values()].map((one): [string, string] => [one.id, one.name]));
      void send(formatLines([{ kind: 'do', speakerId: play.playingId, targetId, text: line }], names), 'ic');
    };
  });

  /**
   * The seat's failed test, and inspiration to spend (the operator, 2026-11-30; the VTT's SRD 5.2 Heroic Inspiration):
   * asked before the story tells the roll, since it rerolls a die of that test and the new roll stands. The rerolled
   * line in place of the roll's, or null (no inspiration, not the seat's, a success, or kept).
   */
  const offerInspiration = async (roll: NeededRoll, actor: string, who: string, made: unknown) => {
    if (roll.kind !== 'test' || actor !== play.playingId) return null;
    const test = Reflect.get(Object(made), 'test');
    const testId = Reflect.get(Object(test), 'test_id');
    const held = inspirationOf(Reflect.get(Object(test), 'inspiration'));
    if (Reflect.get(Object(test), 'success') !== false || held === null || !held.canSpend || typeof testId !== 'string')
      return null;
    const fill = (words: string) => words.replaceAll('{{name}}', who).replaceAll('{{inspiration}}', held.name);
    const spend = fill(INSPIRATION.spend);
    const picked = await new Promise<string | null>((resolve) =>
      setAsking({ prompt: fill(INSPIRATION.offer), options: [spend, INSPIRATION.keep], asker: 'The GM', resolve }),
    );
    if (picked !== spend) return null;
    const spent = await during(spend, spendInspiration(actor, testId));
    if (spent === null) {
      notify(`${held.name} was not spent`, 'The roll stands as it fell.');
      return null;
    }
    setLastRoll({ test: spent });
    return testLine(who, `${roll.label}, rerolled with ${held.name}`, spent);
  };

  /** The seat's line judged for inspiration after its round, unawaited (a background decision, never "processing"). */
  const inspireAfter = (line: ChatMessage) => {
    const seat = play.playingId;
    if (!play.isCampaign || seat === null) return;
    void checkInspiration(chat.id, line.id, seat).then((held) => {
      if (held === null) return;
      const name = castById.get(seat)?.name ?? 'Your character';
      notify(INSPIRATION.granted.replaceAll('{{name}}', name).replaceAll('{{inspiration}}', held.name));
    });
  };

  /**
   * A campaign rewound to a line goes back to that moment's place (docs/DESIGN.md, The play model: a campaign rewinds
   * "back to an earlier moment"): the party where the latest location banner up to it put them (build89's suite, The
   * Lair of Ashmaw: the fork went back to the slag heaps, the party stayed at the hoard, and its fight had no foe).
   */
  /**
   * The person's own line: theirs as typed (role user), the seat's voice, or one they typed in the voice of a character
   * they played earlier in the chat (never a model's). Edited or sent again, it runs the round, its fight check first
   * (build94b's suite, The Masquerade Job, 2026-12-03: Corin's typed strike, edited with the seat now Rhea, was only
   * narrated, and the narrator made a Dexterity check of it with no fight).
   */
  // The GM seat's own line is a narrator line nobody's model wrote (generated false): redone, it is the seat's line and
  // its round runs from it (run101's gm-hooks, chat 9f7f21c9: "Ysolde's rivermen ... rush them" was redone as a
  // narration prompt, so Mags's reply was checked for a fight and the GM's attack never was).
  const ownLine = (message: ChatMessage): boolean =>
    message.role === 'user' ||
    (chat.seat === 'gm' && message.role === 'narrator' && message.generated !== true) ||
    (play.isCampaign &&
      message.speaker_character_id !== null &&
      (message.speaker_character_id === play.playingId || (message.role === 'character' && message.generated === false)));

  const backToThen = async (parentId: string | null) => {
    if (!play.isCampaign || parentId === null) return;
    await during('Going back to that moment', rewindPlace(chat.id, parentId));
    void globalMutate((key) => typeof key === 'string' && /encounter|combat|token|scene/.test(key));
  };

  /**
   * Edit, fork and regenerate (the operator, 2026-11-23): the edited line becomes a new alternative beside the
   * old one, and play runs on from it: the round for the person's own line, the GM's narration after any other.
   */
  const editFork = async (message: ChatMessage, text: string) => {
    roundRef.current += 1;
    if (writing) reply.stop();
    const copy = await create({
      chat_id: chat.id,
      parent_id: message.parent_id,
      role: message.role,
      channel: message.channel,
      ...(message.speaker_character_id === null ? {} : { speaker_character_id: message.speaker_character_id }),
      swipes: [text],
    });
    setLeafId(copy.id);
    await backToThen(message.parent_id);
    const at = branch.findIndex((one) => one.id === message.id);
    if (ownLine(message)) await playRound(copy, [...(at === -1 ? branch : branch.slice(0, at)), copy]);
    else if (message.channel === 'ic') await narrateAfter(copy.id);
  };

  /**
   * The person's own line put in before someone else's (the operator, 2026-11-24: "interject and fork before
   * this… 'before the npc does that can I do this?'"): saved as a fork from just before that line, in the seat's
   * voice, and the round runs on from it; the line it went before stays on its own branch.
   */
  const interject = async (message: ChatMessage, text: string) => {
    roundRef.current += 1;
    if (writing) reply.stop();
    const own =
      play.isCampaign && play.playingId !== null
        ? { role: 'character' as const, speaker_character_id: play.playingId }
        : { role: chat.seat === 'gm' ? ('narrator' as const) : ('user' as const) };
    const line = await create({
      chat_id: chat.id,
      parent_id: message.parent_id,
      ...own,
      channel: 'ic',
      swipes: [stored(text, 'user_input')],
    });
    setLeafId(line.id);
    await backToThen(message.parent_id);
    const at = branch.findIndex((one) => one.id === message.id);
    await playRound(line, [...(at === -1 ? branch : branch.slice(0, at)), line]);
  };

  /** Another alternative for a reply; with `endpointId`, from that model (AP4), to compare them side by side. */
  /**
   * A new telling the server saved itself (a structured turn: its lines, straight under the old line's parent): the
   * page follows that fork, the old telling a branch arrow away, and adds no swipe of the same words to the old line
   * (build85's suite, 2026-11-28: a story check's rewrite showed twice, as a swipe and again as lines at the end).
   */
  /**
   * The telling the server saved beside a line when its "saved" frame never reached the page (build97's Tavern Start,
   * fennick-hybrid, 2026-12-04: a story check's rewrite saved beside "The clerk's eyes open." while the page stayed on
   * the old line, so the next line forked under it): the newest line under the old one's parent, made after it, and
   * the last line of its run.
   */
  const savedBeside = async (replaced: string): Promise<{ id: string; text: string } | undefined> => {
    const rows = (await list.mutate()) ?? [];
    const old = rows.find((one) => one.id === replaced);
    if (old === undefined) return undefined;
    const newer = (one: ChatMessage) => one.created_at.localeCompare(old.created_at) > 0;
    let found = rows
      .filter((one) => one.id !== old.id && one.parent_id === old.parent_id && newer(one))
      .sort((a, b) => a.created_at.localeCompare(b.created_at))
      .at(-1);
    // Down its run: the lines the same telling saved one under another.
    for (let next = found; next !== undefined;) {
      found = next;
      const at: ChatMessage = next;
      next = rows.filter((one) => one.parent_id === at.id && one.role !== 'user').at(0);
    }
    return found === undefined ? undefined : { id: found.id, text: found.swipes[found.swipe_index ?? 0] ?? '' };
  };
  const tookBeside = async (
    result: { saved?: readonly { id: string; text: string }[] } | null,
    replaced: string,
    /** Told beside (a server turn saved it): found in the chat when its "saved" frame never came. */
    beside = false,
  ): Promise<boolean> => {
    const last = result?.saved?.at(-1) ?? (beside ? await savedBeside(replaced) : undefined);
    if (last === undefined) return false;
    toldBeside.current.set(replaced, last.id);
    await list.mutate();
    setLeafId(last.id);
    // What any saved line gets (takeSaved), but no story check: a telling written again is never checked into another.
    for (const line of result?.saved ?? []) {
      labelSaved(line.id);
      autoTranslate(line.id, line.text);
    }
    return true;
  };
  const regenerate = async (
    message: ChatMessage,
    endpointId?: string,
    /** What the new telling must not do again (a story check's problem: StoryChecks.py). */
    forbid?: Parameters<typeof reply.write>[0]['forbid'],
    /** A flag's choice: 'rewrite' tells it again in place (a further version), 'fork' beside it (a branch). */
    as?: 'rewrite' | 'fork',
  ) => {
    // The person's own line is never rewritten by the model (the operator, 2026-11-22: "The regenerate
    // button is also not working... I can't get a response"; the server refused to voice the seat's
    // character): regenerating it answers it, the round running again from it.
    if (ownLine(message)) {
      // A fork (the operator, 2026-11-22: "It also didnt trigger a fork and stacked up under existing
      // messages"): the line is resubmitted as a new alternative beside the old one, and the round runs
      // from it; the old branch stays, a page of the branch arrows away.
      const at = branch.findIndex((one) => one.id === message.id);
      roundRef.current += 1;
      if (writing) reply.stop();
      setRoundStep('Sending your line again');
      const copy = await create({
        chat_id: chat.id,
        parent_id: message.parent_id,
        role: message.role,
        channel: message.channel,
        ...(message.speaker_character_id === null ? {} : { speaker_character_id: message.speaker_character_id }),
        swipes: [message.swipes[message.swipe_index ?? 0] ?? ''],
      });
      setLeafId(copy.id);
      await playRound(copy, [...(at === -1 ? branch : branch.slice(0, at)), copy]);
      setRoundStep(null);
      return;
    }
    // A line with lines after it is told again in place, as its swipe (in_place: no server turn, nothing saved beside
    // it); the newest line's new telling is saved beside it, the server keeping the speaker's own runs (beside).
    const after = as === 'rewrite' ? true : as === 'fork' ? false : all.some((one) => one.parent_id === message.id);
    const telling = after ? { in_place: true } : { structured: STRUCTURED_TURNS, beside: true };
    // A narration gets another telling, as a further swipe.
    if (message.speaker_character_id === null) {
      setWritingAfter({ parentId: message.parent_id, speakerId: NARRATOR_TURN });
      const told = await storyWrite({
        chat_id: chat.id,
        leaf_id: message.parent_id,
        speaker_id: null,
        mode: 'narrate',
        ...telling,
        ...(endpointId === undefined ? {} : { endpoint_id: endpointId }),
        ...(forbid === undefined ? {} : { forbid }),
      });
      setWritingAfter(null);
      if (await tookBeside(told, message.id, !after)) return;
      if (told === null || told.text.trim() === '') return;
      await update(message, {
        swipes: [...message.swipes, stored(told.text, 'ai_output')],
        swipe_index: message.swipes.length,
      });
      noteCost(message.id, told);
      return;
    }
    // A character's line told again the way it was first told (replyAfter): through the story's guards, the server
    // keeping only the speaker's own lines (build85's suite, 2026-11-28: a rewrite of Garret Lusk's line, asked raw,
    // came back as Pip Tallowmere's speech and was kept as Garret's).
    setWritingAfter({ parentId: message.parent_id, speakerId: message.speaker_character_id });
    const result = await storyWrite({
      chat_id: chat.id,
      leaf_id: message.parent_id,
      speaker_id: message.speaker_character_id,
      ...telling,
      ...(endpointId === undefined ? {} : { endpoint_id: endpointId }),
      ...(forbid === undefined ? {} : { forbid }),
    });
    setWritingAfter(null);
    if (await tookBeside(result, message.id, !after)) return;
    if (result === null || result.text.trim() === '') return;
    await update(message, {
      swipes: [
        ...message.swipes,
        stored(withoutSpeakerPrefix(result.text, castById.get(message.speaker_character_id)?.name ?? ''), 'ai_output'),
      ],
      swipe_index: message.swipes.length,
    });
    noteCost(message.id, result);
  };

  /** Carries on the shown alternative of a character's message, where it stopped. */
  const continueMessage = async (message: ChatMessage) => {
    if (message.speaker_character_id === null) return;
    setWritingAfter({ parentId: message.id, speakerId: message.speaker_character_id });
    const result = await timedWrite({
      chat_id: chat.id,
      leaf_id: message.id,
      speaker_id: message.speaker_character_id,
      mode: 'continue',
    });
    setWritingAfter(null);
    if (result === null || result.text === '') return;
    await update(message, {
      swipes: message.swipes.map((text, index) =>
        index === message.swipe_index ? stored(`${text}${result.text}`, 'ai_output') : text,
      ),
    });
    noteCost(message.id, result);
  };

  /** The person's own next line, written by the model, for the composer. */
  const impersonate = async (): Promise<string | null> => {
    const result = await reply.write({
      chat_id: chat.id,
      leaf_id: leaf,
      speaker_id: nextSpeaker(chat.character_ids, branch, chat.muted_ids, castNames, castTalk, turnOptions),
      mode: 'impersonate',
    });
    return result?.text ?? null;
  };

  /** A summary of the shown branch, for chat settings to fill in. */
  const summarize = async (): Promise<string | null> => {
    try {
      const summary = await summarizeBranch({
        chat_id: chat.id,
        leaf_id: leaf,
        speaker_id: nextSpeaker(chat.character_ids, branch, chat.muted_ids, castNames, castTalk, turnOptions),
      });
      if (summary.dropped > 0) notify('The oldest turns did not fit', `${summary.dropped} were left out of the summary.`);
      return summary.text;
    } catch (error) {
      notify('No summary', error instanceof Error ? error.message : undefined);
      return null;
    }
  };

  /**
   * The X-card (A25): the newest reply on the branch leaves the story at once, no questions asked.
   * Undo puts it back.
   */
  const xCardLatest = async () => {
    const latest = [...branch].reverse().find((message) => message.role === 'character' && !message.x_carded);
    if (latest === undefined) {
      notify('Nothing to X-card yet');
      return;
    }
    // At once, before anything else: the undo only offers the way back.
    const carded = await update(latest, { x_carded: true });
    deferWithUndo(
      'Reply X-carded',
      () => undefined,
      () => void update(carded, { x_carded: false }),
    );
  };

  const openInspector = async () => {
    setInspected('loading');
    try {
      setInspected(
        await inspectPrompt({
          chat_id: chat.id,
          leaf_id: leaf,
          speaker_id: nextSpeaker(chat.character_ids, branch, chat.muted_ids, castNames, castTalk, turnOptions),
        }),
      );
    } catch (error) {
      setInspected(null);
      notify('The prompt could not be read', error instanceof Error ? error.message : undefined);
    }
  };

  /**
   * The shown branch as a file: SillyTavern's JSONL or plain text (every turn, table talk
   * included), or an illustrated EPUB of the story alone (AP10).
   */
  const exportBranch = async (format: 'jsonl' | 'text' | 'epub', illustrate = false) => {
    const speakers = messageViews(branch, all, castById, persona);
    const named = branch.map((message, index) => ({ ...message, name: speakers[index]?.speaker ?? NARRATOR }));
    const nameOf = new Map(named.map((message) => [message.id, message.name]));
    const content =
      format === 'jsonl'
        ? chatToJsonl(
            {
              characterName: castById.get(chat.character_ids[0] ?? '')?.name ?? '',
              userName: persona?.name ?? YOU,
              createdAt: chat.created_at,
            },
            named,
          )
        : format === 'text'
          ? chatToText(named)
          : storyEpub({
              title: chat.title,
              identifier: `urn:rpg-ai:chat:${chat.id}:${leaf ?? 'start'}`,
              language: navigator.language,
              modified: new Date().toISOString(),
              lines: await bookLines(
                storyLines(branch, (message) => nameOf.get(message.id) ?? NARRATOR),
                illustrate,
              ),
            });
    download(content, format);
  };

  /**
   * The book's lines; illustrated (AP10), each long run without a picture gets one drawn of the
   * scene up to its last line. Drawn for the book only: the chat keeps nothing. A picture that
   * can't be drawn is left out, and the book is made without it.
   */
  const bookLines = async (lines: StoryLine[], illustrate: boolean): Promise<StoryLine[]> => {
    if (!illustrate) return lines;
    const points = illustrationPoints(lines);
    const drawn = [...lines];
    // One at a time, chained: an image model is slow, and each picture follows the story so far.
    await points.reduce(async (previous, index, done) => {
      await previous;
      const line = drawn[index];
      if (line?.id === undefined) return;
      notify('Drawing pictures for the book', `${done + 1} of ${points.length}`);
      const picture = await drawPicture({ kind: 'scene', chat_id: chat.id, leaf_id: line.id }).catch(() => null);
      if (picture !== null) drawn[index] = { ...line, images: [picture.image] };
    }, Promise.resolve());
    return drawn;
  };

  const download = (content: string | Uint8Array<ArrayBuffer>, format: keyof typeof EXPORT_FILES) => {
    const file = EXPORT_FILES[format];
    const url = URL.createObjectURL(new Blob([content], { type: file.type }));
    const link = Object.assign(document.createElement('a'), {
      href: url,
      download: `${chat.title.replace(/[^\w.-]+/g, '_')}.${file.ending}`,
    });
    link.click();
    URL.revokeObjectURL(url);
  };

  const fork = (message: ChatMessage, step: -1 | 1) => {
    const { siblings, index } = siblingsOf(all, message);
    const target = siblings[index + step];
    if (target !== undefined) setLeafId(latestLeaf(all, target.id)?.id ?? target.id);
  };

  /** Moves a message up its branch (A9), where the message above has no other reply. */
  const moveUp = async (message: ChatMessage) => {
    try {
      await moveMessageUp(message.id);
      await list.mutate();
    } catch (error) {
      notify('Not moved', error instanceof Error ? error.message : undefined);
    }
  };
  /** The only reply under `id`, if it has exactly one. */
  const onlyReply = (id: string) => {
    const replies = all.filter((one) => one.parent_id === id);
    return replies.length === 1 ? replies[0] : undefined;
  };

  const deleteMessage = (message: ChatMessage) => {
    hidden.hide([message.id]);
    setLeafId(message.parent_id);
    deferWithUndo(
      'Message deleted',
      () => void remove(message),
      () => hidden.show([message.id]),
    );
  };

  // Auto-reply (audit gap 6): a quiet group's next member speaks by itself, never over a reply
  // being written, a seat change being saved, or a paused table.
  useAutoReply({
    seconds: chat.character_ids.length > 1 ? (groupModes.auto_seconds ?? 0) : 0,
    ready: !writing && writingAfter === null && !seatSaving && !chat.paused && list.data !== undefined,
    quietKey: leaf ?? '',
    onTurn: () => void replyAfter(leaf, branch),
  });

  // What the ⋯ menu held is in the right pop-out (the operator, 2026-11-22: "Everything in the ... can
  // move to the right pop out"), grouped as it was.
  const chatActions: ActionGroup[] = [
    {
      label: 'Play',
      actions: (
        [
          {
            label: chat.paused ? 'Resume' : 'Pause',
            icon: chat.paused ? Play : Pause,
            run: () =>
              void updateChat(chat, { paused: !chat.paused }).then(() =>
                notify(
                  chat.paused ? 'Resumed' : 'Paused',
                  chat.paused ? undefined : 'No story turns until you resume. The GM still answers.',
                ),
              ),
          },
          play.isCampaign
            ? {
                label: play.ending ? 'Ending the session…' : 'End session',
                icon: Flag,
                disabled: play.ending || endSession.ending,
                run: () =>
                  void play.endSession(branch.at(-1) ?? null).then((marker) => {
                    if (marker !== null) setLeafId(marker);
                    if (endSession.available) void endSession.end();
                    if (marker !== null) void refreshStatusLine(chat.id, marker);
                  }),
              }
            : endSession.available
              ? {
                  label: endSession.ending ? 'Writing the session report…' : 'End session',
                  icon: Flag,
                  disabled: endSession.ending,
                  run: () => void endSession.end(),
                }
              : null,
          { label: 'Chat settings', icon: Settings2, run: () => setSettingsOpen(true) },
        ] as (ChatAction | null)[]
      ).filter((one): one is ChatAction => one !== null),
    },
    {
      label: 'Scene and story',
      actions: (
        [
          {
            label: drawing ? 'Drawing the scene…' : 'Picture of the scene',
            icon: ImageIcon,
            disabled: drawing || chat.character_ids.length === 0,
            run: () => void drawScene(),
          },
          running !== undefined ? { label: 'Scenario', icon: Clock3, run: () => setScenarioOpen(true) } : null,
          { label: 'Every branch', icon: GitFork, run: () => setTreeOpen(true) },
          { label: 'Names without lore', icon: BookOpen, run: () => setNamesOpen(true) },
        ] as (ChatAction | null)[]
      ).filter((one): one is ChatAction => one !== null),
    },
    {
      label: 'Export',
      actions: [
        { label: 'For SillyTavern', icon: Download, run: () => void exportBranch('jsonl') },
        { label: 'As text', icon: Download, run: () => void exportBranch('text') },
        { label: 'As a book (EPUB)', icon: BookOpen, run: () => void exportBranch('epub') },
        { label: 'As an illustrated book', icon: BookOpen, run: () => void exportBranch('epub', true) },
      ],
    },
    {
      label: 'Tools',
      actions: [
        { label: 'Inspect the prompt', icon: ScanText, run: () => void openInspector() },
        { label: 'Reload the app', icon: RotateCw, run: () => window.location.reload() },
      ],
    },
  ];
  useEffect(() => setContextActions(chatActions));
  useEffect(() => () => setContextActions(null), []);
  // Only a chat that never loaded shows the problem (the operator, 2026-11-22: "When I switch tabs and come
  // back to chat in progress I get a NetworkError"): coming back re-reads the chat before a phone's network
  // is up, and that failed re-read replaced the chat, round and all. The chat stays; SWR tries again.
  if (list.error !== undefined && list.data === undefined)
    return <LoadProblem what='this chat' error={list.error} onRetry={() => list.mutate()} />;

  const pending = writingAfter === null ? undefined : castById.get(writingAfter.speakerId);
  const options = <T extends { id: string; name: string }>(rows: readonly T[] | undefined) =>
    (rows ?? []).map(({ id, name }) => ({ id, name }));

  return (
    <CanonOff.Provider
      value={
        chat.canon_checks === false
          ? null
          : () =>
              void updateChat(chat, { canon_checks: false }).then(() =>
                notify('Canon warnings are off for this campaign', 'Turn them back on in the chat settings.'),
              )
      }
    >
      <div
        // The window's height less the bar (3rem) and AppPage's padding (2.5rem): no scroll on a short chat.
        className='flex min-h-[calc(100svh-5.5rem)] flex-col bg-cover bg-fixed bg-center'
        // The chat's picture (A31) sits behind; the header and messages keep a solid background so
        // text never depends on the picture for contrast.
        style={background === null ? undefined : { backgroundImage: `url(${JSON.stringify(background)})` }}
      >
        {inAppBar(
          <>
            {campaign?.resolution_mode != null && (
              // The mode in force, always in view (A66).
              <Badge
                variant='outline'
                className='shrink-0 max-sm:hidden'
                title={`${campaign.name}: ${MODE_HINTS[campaign.resolution_mode]}`}
              >
                {MODE_LABELS[campaign.resolution_mode]}
              </Badge>
            )}
            {/* Wraps inside the screen on a phone: never wider than the bar (the audit's 780 px phone). */}
            <div className='flex min-w-0 flex-nowrap items-center justify-end gap-1'>
              {play.isCampaign && (
                // The app bar is the play screen's views as tabs (the operator, 2026-11-22: "The app bar becomes
                // tabbed views. Chat, Map, and any other views we add later").
                <div role='tablist' aria-label='Views' className='mr-auto flex items-center gap-1 rounded-lg bg-muted p-1'>
                  {PLAY_VIEWS.map(({ id, label, icon: Icon }) => (
                    <button
                      key={id}
                      type='button'
                      role='tab'
                      aria-selected={view === id}
                      aria-label={label}
                      onClick={() => setView(id)}
                      className={cn(
                        'flex h-9 items-center gap-1.5 rounded-md px-3 text-sm font-medium text-muted-foreground transition-colors',
                        view === id && 'bg-background text-foreground shadow-sm',
                      )}
                    >
                      <Icon aria-hidden className='size-4' />
                      <span className='max-sm:sr-only'>{label}</span>
                    </button>
                  ))}
                </div>
              )}
              {play.isCampaign && (
                // Every piece of context lives in the right-hand panel (the operator, 2026-11-21); its button is
                // the rightmost in the bar, beside the panel it opens (the operator, 2026-11-22).
                <Button
                  type='button'
                  variant='ghost'
                  className='h-11 max-sm:w-11 max-sm:px-0'
                  aria-label='Context'
                  onClick={toggleContext}
                >
                  <PanelRight aria-hidden className='size-4' />
                  <span className='max-sm:sr-only'>Context</span>
                </Button>
              )}
            </div>
          </>,
        )}
        {endSession.problem !== null && (
          <p role='alert' className='mx-auto w-full max-w-3xl px-3 pb-3 text-sm text-destructive'>
            {endSession.problem}
          </p>
        )}
        {!recapHidden && (
          // "Previously…" (AP2): the rolling summary at the top when the session starts.
          <div className='mx-auto w-full max-w-3xl px-3 pb-3'>
            <Recap
              summary={chat.summary}
              onRead={canSpeak ? () => readAloud(null, chat.summary) : undefined}
              onHide={() => setRecapHidden(true)}
            />
          </div>
        )}
        {view === 'map' && (
          <MapView
            campaignId={chat.campaign_id ?? null}
            gm={chat.seat === 'gm'}
            seatPersonId={chat.seat === 'gm' ? null : play.playingId}
            onAct={act}
            naming={naming}
            onOpenRecord={(personId) => {
              if (!chat.campaign_id) return;
              drawer?.open(
                <RecordPage world={chat.campaign_id} kind='person' id={personId} viewer={drawerViewer} />,
                castById.get(personId)?.name ?? 'Person',
              );
            }}
          />
        )}
        <EntityLinksProvider campaignId={chat.campaign_id ?? null} entities={linkable} viewer={drawerViewer}>
          <ol
            className={cn(
              'mx-auto flex w-full max-w-3xl flex-1 flex-col gap-5 px-3 pb-4',
              view === 'map' && 'hidden',
              TEXT_SIZE_CLASS[settings.textSize],
              settings.chatLayout === 'document' && 'gap-3 font-serif',
              background !== null && 'bg-background pt-3',
            )}
            aria-label='Chat'
            aria-live='polite'
            // The log is still being worked on while a round runs (an NPC authored, the fight check), not only while
            // a reply streams: a reader waits, and so does the live test (build62 live run, 2026-11-24: the next
            // line went in while the GM's fight line was still being read, and the fight never started from it). And
            // while the server works on the turn with nothing streamed yet (build89's suite, The Haunted Manor's
            // ooc-diary: the GM's answer queued 12 s on the server, the log read idle, and the turn was judged before
            // the answer came).
            aria-busy={busy || authoring !== null}
          >
            {list.data === undefined && <SkeletonRows rows={4} avatar />}
            {list.data !== undefined && views.length === 0 && writingAfter === null && !hidden.pending && (
              <li className='rounded-xl border border-dashed p-6 text-center text-muted-foreground'>
                Say something to begin.
              </li>
            )}
            {views.map((view) => {
              const message = byId(view.id);
              if (message === undefined) return null;
              // Display-only regex scripts (A33) change how a message looks here, never what is saved.
              const placement: RegexPlacement | null =
                message.role === 'user' ? 'user_input' : message.role === 'character' ? 'ai_output' : null;
              const depth = branch.length - 1 - branch.findIndex((one) => one.id === message.id);
              const regexed =
                placement === null ? view : { ...view, text: applyRegex(view.text, scripts, placement, 'display', depth) };
              // A note the table GM proposes (A11) is shown apart, for a player to add; the answer without it.
              const proposal = message.channel === 'gm' && message.role === 'narrator' ? proposedNote(regexed.text) : null;
              const shown = proposal === null ? regexed : { ...regexed, text: proposal.rest };
              // A roll line's possible outcomes: its own when it is the stakes line, else its stakes line's (the line it
              // follows); null when none were stated (the operator, 2026-12-13).
              const rollOutcomes =
                message.channel === 'roll'
                  ? (statedOutcomes(view.text) ??
                    (message.parent_id == null ? null : statedOutcomes(shownSwipe(byId(message.parent_id)))))
                  : undefined;
              return (
                <li key={view.id}>
                  <MessageItem
                    layout={settings.chatLayout}
                    names={everyName}
                    naming={naming}
                    message={shown}
                    outcomes={rollOutcomes}
                    cost={replyCost.get(message.id)}
                    proposal={
                      proposal === null
                        ? undefined
                        : {
                            label: TABLE.note_labels[proposal.note.kind],
                            text: proposal.note.text,
                            added: hasNote(chat.table_notes, proposal.note),
                            onAdd: () => void addNote(proposal.note),
                          }
                    }
                    onSwipe={(step) => void update(message, { swipe_index: message.swipe_index + step })}
                    onRegenerate={
                      message.role === 'character' && !writing && roundStep === null
                        ? () => void regenerate(message)
                        : undefined
                    }
                    onRegenerateWith={
                      message.role === 'character' && !writing && modelList.length > 1
                        ? {
                            models: modelList.map((one) => ({ id: one.id, name: one.name })),
                            run: (endpointId) => void regenerate(message, endpointId),
                          }
                        : undefined
                    }
                    onFork={(step) => fork(message, step)}
                    onEdit={(text) =>
                      void update(message, {
                        swipes: message.swipes.map((old, index) => (index === message.swipe_index ? text : old)),
                      })
                    }
                    onEditFork={!writing && roundStep === null ? (text) => void editFork(message, text) : undefined}
                    onInterject={
                      message.channel === 'ic' &&
                      message.role !== 'system' &&
                      !(play.isCampaign && play.playingId !== null && message.speaker_character_id === play.playingId) &&
                      message.role !== 'user'
                        ? (text) => void interject(message, text)
                        : undefined
                    }
                    onBookmark={() => void update(message, { bookmarked: !message.bookmarked })}
                    onMoveUp={
                      message.parent_id !== null && onlyReply(message.parent_id) !== undefined && !writing
                        ? () => void moveUp(message)
                        : undefined
                    }
                    onMoveDown={(() => {
                      const below = onlyReply(message.id);
                      return below !== undefined && !writing ? () => void moveUp(below) : undefined;
                    })()}
                    onBranch={() => {
                      setLeafId(message.id);
                      notify(
                        play.isCampaign ? 'Rewound to here' : 'Branching from here',
                        play.isCampaign
                          ? 'The story goes on from this line; what came after stays as a branch.'
                          : 'Your next message starts a new branch.',
                      );
                    }}
                    branchLabel={play.isCampaign ? 'Rewind to here' : undefined}
                    onForkCampaign={
                      play.isCampaign
                        ? () =>
                            void play
                              .fork(message, branch)
                              .then((id) => {
                                if (id !== null) {
                                  notify('Forked', 'A new campaign goes on from that line.');
                                  router.push(`/play/${id}`);
                                }
                              })
                              .catch((error: unknown) =>
                                notify(
                                  'The campaign was not forked',
                                  error instanceof Error ? error.message : String(error),
                                ),
                              )
                        : undefined
                    }
                    onDelete={() => deleteMessage(message)}
                    onXCard={(reason) => {
                      void update(message, { x_carded: !message.x_carded });
                      // A reason given is kept for the GM as a table note, so the story stays away from it.
                      if (!message.x_carded && reason !== '')
                        void addNote({ kind: 'tone', text: `X-card: keep away from ${reason}` });
                    }}
                    onHide={() => void update(message, { hidden: !message.hidden })}
                    onContinue={
                      message.role === 'character' && message.id === leaf && !writing
                        ? () => void continueMessage(message)
                        : undefined
                    }
                    onSpeak={canSpeak ? () => readAloud(message.speaker_character_id, shown.text) : undefined}
                    onSpeakFrom={canSpeak ? () => readThrough(message.id) : undefined}
                    onFeedback={
                      feedbackOn && message.role !== 'user'
                        ? {
                            given: feedbackGiven.get(message.id) ?? null,
                            send: (verdict, reason, note) => void sendFeedback(message.id, verdict, reason, note),
                            withdraw: (verdict) => void withdrawFeedback(message.id, verdict),
                          }
                        : undefined
                    }
                    translation={translationOf(message.id)}
                    canon={canonNotices.get(message.id)}
                    revision={message.revision ?? null}
                    labels={readLabels(Reflect.get(message, 'line_labels'))}
                    decisions={decisionsByMessage.get(message.id)}
                  />
                  <StoryFlag
                    flag={flagOf(message)}
                    busy={writing || writingAfter !== null}
                    onRewrite={() => {
                      const flagged = flagOf(message);
                      unflag(message.id);
                      void regenerate(
                        message,
                        undefined,
                        { names: [], span: '', reason: 'story', note: flagged?.note ?? '' },
                        'rewrite',
                      );
                    }}
                    onFork={() => {
                      const flagged = flagOf(message);
                      unflag(message.id);
                      void regenerate(
                        message,
                        undefined,
                        { names: [], span: '', reason: 'story', note: flagged?.note ?? '' },
                        'fork',
                      );
                    }}
                    onDismiss={() => {
                      unflag(message.id);
                      // Dismissed on the line itself, so it stays dismissed on any page.
                      if (message.flags?.length) void update(message, { flags: null }).catch(() => undefined);
                    }}
                    onCarry={() => {
                      // The line stands and the records follow it (the operator, 2026-12-11: "There should be an
                      // option for add to inventory"): the thing it brings out is now the speaker's.
                      const who =
                        message.speaker_character_id === null
                          ? ''
                          : (castById.get(message.speaker_character_id)?.name ?? '');
                      const item = storyFlags.get(message.id)?.item;
                      unflag(message.id);
                      void carryFromLine(chat.id, message.id, who, item?.id).then((name) => {
                        if (name === null)
                          notify('Nothing added', `${item?.name ?? 'The item'} could not be given; add it from the sheet.`);
                        else {
                          notify(`${who || 'They'} now carry ${name}`);
                          void globalMutate((key) => typeof key === 'string' && /sheet|inventor|item/.test(key));
                        }
                      });
                    }}
                  />
                </li>
              );
            })}
            {(writingAfter !== null || held !== null) && (
              // The narrator's stream splits as it comes (the operator, 2026-11-21: "As soon as the model
              // types the character's name it should transition to them typing"): each part shows under
              // whoever it belongs to, the last one writing.
              <>
                {shownParts.map((part, index) => {
                  // An empty part shows nothing: the status line below says who is writing.
                  if (part.text.trim() === '') return null;
                  const member = part.speaker_id === null ? null : castById.get(part.speaker_id);
                  const last = writingAfter !== null && index === shownParts.length - 1;
                  return (
                    // Stream parts have no identity beyond their place in the stream.
                    <li key={index}>
                      <MessageItem
                        layout={settings.chatLayout}
                        names={everyName}
                        naming={naming}
                        writing={last}
                        message={{
                          id: `writing-${index}`,
                          role:
                            member == null && part.name === undefined
                              ? shownSpeaker === NARRATOR_TURN
                                ? 'narrator'
                                : 'character'
                              : 'character',
                          channel: 'ic',
                          speaker:
                            member?.name ?? part.name ?? pending?.name ?? (shownSpeaker === '' ? TABLE.gm_name : NARRATOR),
                          avatar:
                            member?.avatar ?? (member == null && part.name === undefined ? (pending?.avatar ?? null) : null),
                          text: part.text,
                          swipe: { index: 0, count: 1 },
                          fork: { index: 0, count: 1 },
                          bookmarked: false,
                          images: [],
                        }}
                      />
                    </li>
                  );
                })}
              </>
            )}
            {waitingSign !== null && authoring === null && (
              <li>
                <p role='status' className='flex items-center gap-2 px-1 text-sm text-muted-foreground'>
                  <LoaderCircle aria-hidden className='size-4 animate-spin motion-reduce:animate-none' /> {waitingSign}…
                </p>
              </li>
            )}
            {roundStep !== null && authoring === null && !writing && (
              <li>
                <p role='status' className='flex items-center gap-2 px-1 text-sm text-muted-foreground'>
                  <LoaderCircle aria-hidden className='size-4 animate-spin' /> {roundStep}…
                </p>
              </li>
            )}
            {authoring !== null && (
              // The GM authoring an NPC the story needs, before the round goes on.
              <li>
                <div role='status' className='grid gap-2 rounded-lg border border-dashed px-3 py-3 text-sm'>
                  <span className='font-medium'>Authoring new NPC ({authoring.name})</span>
                  <div
                    role='progressbar'
                    aria-label={`Authoring ${authoring.name}`}
                    aria-valuemin={0}
                    aria-valuemax={Math.max(1, authoring.step.total)}
                    aria-valuenow={authoring.step.done}
                    className='h-2 overflow-hidden rounded-full bg-muted'
                  >
                    <div
                      className='h-full rounded-full bg-primary transition-[width] duration-500'
                      style={{
                        width: `${Math.max(8, Math.round((authoring.step.done / Math.max(1, authoring.step.total)) * 100))}%`,
                      }}
                    />
                  </div>
                  <span className='text-xs text-muted-foreground'>{authoring.step.label}…</span>
                </div>
              </li>
            )}
          </ol>
        </EntityLinksProvider>
        <div ref={end} />
        {speaking !== null && (
          // While anything is read aloud, a way to stop it.
          <div className='sticky bottom-2 z-10 mx-auto flex w-full max-w-3xl justify-end px-3'>
            <Button type='button' variant='secondary' className='h-11 gap-2 shadow-md' onClick={stopReading}>
              <Square aria-hidden className='size-4' /> Stop reading
            </Button>
          </div>
        )}
        {asking !== null && (
          <ScriptPrompt
            prompt={asking.prompt}
            options={asking.options}
            asker={asking.asker}
            other={asking.other}
            onAnswer={(answer) => {
              asking.resolve(answer);
              setAsking(null);
            }}
          />
        )}
        {staged !== undefined && settings.showExpressions && (
          // The stage (A4): the latest speaker, as their line feels.
          <figure className='mx-auto flex w-full max-w-3xl items-end justify-center px-3'>
            <TalkingSprite
              image={staged.image}
              talkingImage={
                sprites.find((sprite) => sprite.character_id === staged.character_id && sprite.label === TALKING_LABEL)
                  ?.image ?? null
              }
              speaking={speaking === staged.character_id}
              alt={`${castById.get(staged.character_id)?.name ?? 'The speaker'}, ${staged.label}`}
            />
          </figure>
        )}
        {/* The decision model picks who speaks (the operator, 2026-11-21: the turn bar is obsolete); the
          bar stays only for the manual orders chosen in the chat's settings. */}
        {chat.character_ids.length > 1 && groupModes.order !== 'decide' && (
          <NextSpeaker
            cast={chat.character_ids.flatMap((id) => {
              const character = castById.get(id);
              return character === undefined ? [] : [{ id, name: character.name }];
            })}
            picked={picked}
            upNext={nextSpeaker(chat.character_ids, branch, chat.muted_ids, castNames, castTalk, turnOptions)}
            onPick={setPicked}
          />
        )}
        {/* Screenless play's state, for a screen reader too (the operator, 2026-11-25). */}
        <p className='sr-only' aria-live='assertive'>
          {screenless
            ? heardState === 'listening'
              ? 'Listening for your turn'
              : heardState === 'sorting'
                ? 'Understanding your turn'
                : heardState === 'paused'
                  ? 'Listening paused'
                  : ''
            : ''}
        </p>
        <Composer
          seatSwitch={seatSwitch}
          onVoice={voiceTurn}
          speechOptions={speechOptions.data ?? undefined}
          queue={
            // Every chat's turn is queued Say, Do and Out of game items (the operator, 2026-11-21: the
            // Story / Table talk / Ask the GM switch is gone). Outside a campaign the person speaks as
            // their persona.
            {
              me: play.isCampaign
                ? play.playingId === null
                  ? null
                  : { id: play.playingId, name: castById.get(play.playingId)?.name ?? 'You' }
                : { id: 'persona', name: persona?.name ?? 'You' },
              // Shown as the party knows them (the operator, 2026-12-04: "The target selector in action/speak shows
              // true names not present aliases"): a person whose name no PC has learned is their description; the
              // line still carries their id.
              speakers: chat.character_ids.flatMap((id) => {
                const member = castById.get(id);
                return member === undefined ? [] : [{ id, name: caption(shownName(member.name, naming)) }];
              }),
              present: [
                ...chat.character_ids.flatMap((id) => {
                  const member = castById.get(id);
                  return member === undefined || id === play.playingId
                    ? []
                    : [{ id, name: caption(shownName(member.name, naming)) }];
                }),
                // Who else the story has in view: anyone of the campaign's people named in the last
                // few lines (a hostile, an NPC), so a Do or Say can be aimed at them.
                ...(cast.data ?? [])
                  .filter((one) => !chat.character_ids.includes(one.id) && one.id !== play.playingId)
                  .filter((one) => {
                    const first = one.name.split(/\s+/)[0] ?? one.name;
                    return branch
                      .slice(-8)
                      .some((message) =>
                        (message.swipes[message.swipe_index ?? 0] ?? '').includes(first.length >= 3 ? first : one.name),
                      );
                  })
                  .slice(0, 12)
                  .map((one) => ({ id: one.id, name: caption(shownName(one.name, naming)) })),
              ],
            }
          }
          onCheckCanon={checkDraft}
          writing={busy}
          // Not before the seat's character is known: a line would be saved as "You" (the run's first line).
          disabled={list.data === undefined || (play.isCampaign && play.playingId !== null && !castById.has(play.playingId))}
          onSend={(text, channel, images, questions) => void send(text, channel, images, questions)}
          onStop={stopAll}
          onImpersonate={chat.character_ids.length > 0 ? impersonate : undefined}
          onNarrate={chat.character_ids.length > 0 ? () => void narrate() : undefined}
          onCommand={(command) => void runCommand(command)}
          onScript={(script, setInput) => void runUserScript(script, setInput)}
          castNames={chat.character_ids.flatMap((id) => castById.get(id)?.name ?? [])}
          repliesWritten={repliesWritten}
          quickReplies={(quickList.data ?? [])
            .filter((reply) => reply.enabled)
            .map((reply) => ({
              id: reply.id,
              label: reply.label,
              action: reply.action,
              channel: reply.channel,
              autoRun: reply.auto_run,
              text: expandMacros(reply.message, {
                char:
                  castById.get(
                    nextSpeaker(chat.character_ids, branch, chat.muted_ids, castNames, castTalk, turnOptions) ?? '',
                  )?.name ?? NARRATOR,
                user: persona?.name ?? DEFAULT_USER_NAME,
              }),
            }))}
        />
        {/* The context lives in the app wrapper's right-hand sidebar (the framework's pop-out from the
            right, as the navigation is from the left). */}
        <SidebarContent title='Context'>{CONTEXT_SIDEBAR}</SidebarContent>
        <SheetPanel
          open={sheetOpen}
          onOpenChange={setSheetOpen}
          cast={chat.character_ids.flatMap((id) => {
            const character = castById.get(id);
            return character === undefined ? [] : [{ id, name: character.name }];
          })}
          initial={play.playingId}
        />
        <RollSheet
          open={rollOpen}
          onOpenChange={setRollOpen}
          rollers={chat.character_ids.flatMap((id) => {
            const character = castById.get(id);
            return character === undefined ? [] : [{ id, name: character.name }];
          })}
          initial={play.playingId}
          onRolled={(line) =>
            void addRoll(line).catch((error: unknown) =>
              notify('The roll was not recorded', error instanceof Error ? error.message : undefined),
            )
          }
        />
        <Sheet open={namesOpen} onOpenChange={setNamesOpen}>
          <SheetContent
            side={mobile ? 'bottom' : 'right'}
            className='max-h-[92svh] w-full overflow-y-auto pb-safe sm:max-w-xl'
          >
            <SheetHeader>
              <SheetTitle>Names without lore</SheetTitle>
              <SheetDescription>Names this story keeps using that nothing describes yet.</SheetDescription>
            </SheetHeader>
            <div className='p-4'>
              {namesOpen && (
                <NamesWithoutLore
                  names={namesWithoutLore(
                    branch
                      .filter((one) => one.channel === 'ic' && !one.x_carded)
                      .map((one) => one.swipes[one.swipe_index] ?? ''),
                    [
                      ...chat.character_ids.flatMap((id) => castById.get(id)?.name ?? []),
                      ...(persona === null ? [] : [persona.name]),
                      ...(entryList.data ?? []).flatMap((entry) => entry.keys),
                    ],
                  )}
                  books={[...(lorebookList.data ?? [])].sort(
                    (a, b) => Number(chat.lorebook_ids.includes(b.id)) - Number(chat.lorebook_ids.includes(a.id)),
                  )}
                  onAdd={(name, bookId) =>
                    writeProblem(createEntry({ lorebook_id: bookId, keys: [name], comment: name }), 'Not saved')
                  }
                />
              )}
            </div>
          </SheetContent>
        </Sheet>
        <Sheet open={scenarioOpen && running !== undefined} onOpenChange={setScenarioOpen}>
          <SheetContent
            side={mobile ? 'bottom' : 'right'}
            className='max-h-[92svh] w-full overflow-y-auto pb-safe sm:max-w-xl'
          >
            <SheetHeader>
              <SheetTitle>{running?.name ?? 'Scenario'}</SheetTitle>
              <SheetDescription>The state in play. The GM reads it every turn.</SheetDescription>
            </SheetHeader>
            <div className='p-4'>
              {running !== undefined && (
                <ScenarioPlay
                  scenario={running}
                  onChange={(next) =>
                    void updateScenario(running, next).catch((error: unknown) =>
                      notify('Not saved', error instanceof Error ? error.message : undefined),
                    )
                  }
                />
              )}
            </div>
          </SheetContent>
        </Sheet>
        <Sheet open={treeOpen} onOpenChange={setTreeOpen}>
          <SheetContent
            side={mobile ? 'bottom' : 'right'}
            className='max-h-[92svh] w-full overflow-y-auto pb-safe sm:max-w-xl'
          >
            <SheetHeader>
              <SheetTitle>Every branch</SheetTitle>
              <SheetDescription>Choose a message to show the branch through it.</SheetDescription>
            </SheetHeader>
            <div className='p-4'>
              <BranchTree
                // Only while the sheet is open: it walked the whole chat on every render, every streamed word.
                rows={(treeOpen ? treeRows(all, new Set(branch.map((message) => message.id))) : []).map((row) => ({
                  id: row.message.id,
                  speaker: treeOpen
                    ? (messageViews([row.message], all, castById, persona)[0]?.speaker ?? NARRATOR)
                    : NARRATOR,
                  text: row.message.swipes[row.message.swipe_index] ?? '',
                  depth: row.depth,
                  onPath: row.onPath,
                  leaf: row.leaf,
                }))}
                onPick={(id) => {
                  setLeafId(latestLeaf(all, id)?.id ?? id);
                  setTreeOpen(false);
                }}
              />
            </div>
          </SheetContent>
        </Sheet>
        <Sheet open={inspected !== null} onOpenChange={(open) => !open && setInspected(null)}>
          <SheetContent
            side={mobile ? 'bottom' : 'right'}
            className='max-h-[92svh] w-full overflow-y-auto pb-safe sm:max-w-xl'
          >
            <SheetHeader>
              <SheetTitle>Context</SheetTitle>
              <SheetDescription>What the model would read for the next reply.</SheetDescription>
            </SheetHeader>
            <div className='p-4'>
              {inspected === 'loading' ? (
                <SkeletonRows rows={5} />
              ) : (
                inspected !== null && <ContextInspector prompt={inspected} />
              )}
            </div>
          </SheetContent>
        </Sheet>
        <ChatSettings
          campaign={play.isCampaign}
          profiles={profileList.data ?? []}
          open={settingsOpen}
          onOpenChange={setSettingsOpen}
          value={{
            title: chat.title,
            persona_id: chat.persona_id,
            preset_id: chat.preset_id,
            endpoint_id: chat.endpoint_id,
            author_note: chat.author_note,
            lorebook_ids: chat.lorebook_ids,
            lore_settings: chat.lore_settings as LoreSettingsValue,
            system_prompt: chat.system_prompt,
            summary: chat.summary,
            tags: chat.tags,
            folder: chat.folder,
            muted_ids: chat.muted_ids,
            background: chat.background,
            objectives: chat.objectives,
            content_rating: chat.content_rating,
            canon_checks: chat.canon_checks !== false,
            narrator_style: chat.narrator_style as NarratorStyle,
            seat: chat.seat,
            lines: chat.lines,
            veils: chat.veils,
            table_notes: chat.table_notes,
            campaign_id: chat.campaign_id,
            scenario_id: chat.scenario_id,
            group_settings: chat.group_settings as GroupSettings,
          }}
          scenarios={(scenarioList.data ?? []).map((one) => ({ id: one.id, name: one.name }))}
          campaigns={(campaignList.data ?? []).map((one) => ({ id: one.id, name: one.name }))}
          cast={chat.character_ids.flatMap((id) => {
            const character = castById.get(id);
            return character === undefined ? [] : [{ id, name: character.name }];
          })}
          folders={foldersOf(chatList.data ?? [])}
          onSummarize={summarize}
          drawBackground={() => drawPicture({ kind: 'background', chat_id: chat.id, leaf_id: leaf })}
          personas={options(personaList.data)}
          presets={options(presetList.data)}
          endpoints={options(modelList)}
          lorebooks={options(lorebookList.data)}
          onSave={(next) => void updateChat(chat, next)}
        />
      </div>
    </CanonOff.Provider>
  );
}

export function ChatView({ id }: { id: string }): ReactElement {
  const chat = chats.useOne(id);
  if (chat.error !== undefined && chat.data === undefined)
    return <LoadProblem what='this chat' error={chat.error} onRetry={() => chat.mutate()} />;
  if (chat.data === undefined) return <SkeletonRows rows={4} avatar />;
  return <ChatSurface chat={chat.data} />;
}

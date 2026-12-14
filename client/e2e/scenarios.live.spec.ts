// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * Complete runs of each D&D scenario with the decision models' expected answers for every turn (the operator,
 * 2026-11-25: "I want your tests to include complete runs of each DnD scenario, including expected decision model
 * results for every turn. You'll compare each mismatch to determine if it is a fault or a fluke from LLM
 * randomness").
 *
 * Each e2e/scenarios/<slug>.json is played through the real page as the test user: the scenario started with its
 * seat, then every turn's items queued and sent as one turn. After each turn the chat's decision calls since it was
 * sent are read (GET /v1/decision_call) and held to the turn's expectations. A mismatch is asked again three times,
 * unrecorded (POST /v1/ai_chat/decision_replay), so the report shows whether the decision holds for the same input
 * or flips, and by how far the expected option lost.
 *
 * The report (scenario-<slug>.json in the test's output) is what's judged afterwards: a mismatch whose expectation is
 * right for the state the model read is a fault; one where the narration (the narrator's own randomness) made the
 * other answer right is a fluke. A run fails only on what is never randomness: the page breaking, a turn that never
 * settles, a fork. Decision mismatches are reported, not failed, so one bad call doesn't hide the rest of the run.
 *
 * Run with PROD_SESSION (the test user's session) and LIVE_ORIGIN; SCENARIOS=slug,slug limits it.
 */
import { randomBytes } from 'node:crypto';
import { appendFileSync, mkdirSync, readFileSync, readdirSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { expect, type Page, test } from '@playwright/test';
import { api } from './support/seed';
import { queue } from './support/turn';
import { storyFaults } from '../src/features/chat/storyFaults';
import { namesPlace } from '../src/features/world/mapStep';
import RPG_CONTRACT from '../../contract/rpg_ai.json';

const SESSION = process.env.PROD_SESSION ?? '';
const HOST = new URL(process.env.LIVE_ORIGIN ?? 'https://rpg.jamesonrgrieve.ca').hostname;
/**
 * One round's wait: 15 minutes on the 72 GB narrator, cold load included, for each lane sharing it (the operator,
 * 2026-11-28: the suite runs scenarios side by side and the servers queue them; build86's suite: Haunted Manor's
 * opening round, six AI turns, ran past 15 minutes behind the other lane's narration, while Tavern Start's took 15).
 */
const TURN = 900_000 * Math.max(1, Number(process.env.SUITE_LANES ?? '1'));
const DIR = join(__dirname, 'scenarios');
const WANTED = (process.env.SCENARIOS ?? '').split(',').filter((one) => one !== '');

test.skip(SESSION === '', "PROD_SESSION: the test user's session");

interface Item {
  kind: 'Do' | 'Say' | 'Out of game';
  text: string;
}
interface Turn {
  step: string;
  /** The seat to take before this turn: a party member's name, or "GM" (the operator, 2026-11-25: "starting
   * character, switch to another character, switch to GM, switch back to first character … ensure continuity"). */
  seat?: string;
  items: Item[];
  expect: Record<string, string>;
  why?: string;
  /** A place the story names that the world didn't have: after the turn it is one location of that name, and the seat
   * is there (the operator, 2026-12-13: "We need the same location creation logic as character creation"). */
  made_place?: string;
  /** Someone the story met this turn made a person of the campaign (just in time): a person new since the last turn
   * whose name holds one of these words ("fiddler|musician"), case aside (the operator, 2026-12-13: "tests for just in time created characters,
   * locations and items"). Read from the wiki, never the app's own decision. */
  made_person?: string;
  /** Something the seat took, bought or found is theirs now: an item in the seat's wiki inventory whose name holds
   * one of these words ("knife|dagger"). */
  made_item?: string;
  /** People at the seat's wiki place after the turn (a party that went together). */
  together?: string[];
  /** People not at the seat's wiki place after the turn (a party split: the operator, 2026-12-13). */
  apart?: string[];
}
/**
 * A fork point (the operator, 2026-11-29: "2 story-rich fork points ... to provide completely different outcomes and
 * exercise different parts of the system", one of them with "at least one combat that must be fully simulated with the
 * vtt"): after the main line, the seat's line at `at` is edited into `line` through the page's own "Save and redo from
 * here", its round judged by `expect`, then `turns` play on that branch. `combat` drives the fight that branch starts
 * to its end: `line` each round until the VTT's encounter is over (at most `rounds`), then the encounter must be over
 * with someone down.
 */
interface Fork {
  name: string;
  at: string;
  line: string;
  expect?: Record<string, string>;
  why?: string;
  /** As a turn's: the place the fork's line goes to, made once, and the seat there. */
  made_place?: string;
  turns?: Turn[];
  combat?: { line: string; rounds?: number };
}
interface Script {
  scenario: string;
  /** The seat played: a pregen's name, "GM", or the name of the character made at `start`. */
  seat: string;
  /**
   * How the person starts (the operator, 2026-12-03: "Each setting must also have at least one DM only run, one freeform
   * character run and one custom character"): the GM's seat, or a character made at start (freeform: a name, narrative
   * play only; described: the builder filled from who they are; new: the builder). A pregen's seat when absent.
   */
  start?:
    | { seat: 'gm' }
    | {
        make: 'freeform' | 'described' | 'new';
        name: string;
        concept?: string;
        /** A new character's builder picks by kind ("species": "Half-Orc"); the first option where none is named. */
        build?: Record<string, string>;
      };
  /** The play style chosen at start (contract campaign.resolution_modes); rules as written when absent. */
  mode?: string;
  turns: Turn[];
  forks?: Fork[];
}
interface Call {
  id: string;
  message_id: string | null;
  purpose: string;
  questions: { key: string; instructions?: string }[];
  state: string;
  answers: Record<string, { choice?: string; probability?: number; scores?: Record<string, number> } | null>;
  status: string;
  created_at: string;
}
interface Verdict {
  purpose: string;
  expected: string;
  got: string;
  ok: boolean;
  call_id: string | null;
  margin: number | null;
  replays: string[];
  state: string;
  note?: string;
}

/**
 * The scripts: this repo's (open content: the SRD's D&D) and any folder SUITE_DIRS names, colon-separated, for scripts
 * that name a setting's own characters and places and so stay in its private vault (the operator, 2026-11-29: testing
 * the other settings; Zephyrex RPG Settings' suites/, the 40k vault's Scripts/).
 */
const DIRS = [DIR, ...(process.env.SUITE_DIRS ?? '').split(':').filter((one) => one !== '')];
const scripts: [string, Script][] = DIRS.flatMap((dir) =>
  readdirSync(dir)
    .filter((file) => file.endsWith('.json'))
    .map((file): [string, Script] => [file.replace(/\.json$/, ''), JSON.parse(readFileSync(join(dir, file), 'utf8'))]),
).filter(([slug]) => WANTED.length === 0 || WANTED.includes(slug));

async function signIn(page: Page): Promise<void> {
  await page.context().addCookies([
    { name: 'zx_session', value: SESSION, domain: HOST, path: '/', secure: true, httpOnly: true, sameSite: 'Lax' },
    {
      name: 'zx_csrf',
      value: randomBytes(24).toString('base64url'),
      domain: HOST,
      path: '/',
      secure: true,
      httpOnly: false,
      sameSite: 'Lax',
    },
  ]);
}

/** Nothing is being written and the story has held still for a while. */
/**
 * The page's weight (run98, the-tavern-start-chaos-freeform: "Target crashed" at turn 14 with the runner's memory scope at
 * half its limit, so the tab hit its own heap): JS heap, DOM nodes, listeners and documents, per turn, for the report.
 */
async function weight(page: Page): Promise<{ memory?: Record<string, number> }> {
  try {
    const session = await page.context().newCDPSession(page);
    await session.send('Performance.enable');
    const { metrics } = await session.send('Performance.getMetrics');
    await session.detach();
    const wanted = ['JSHeapUsedSize', 'JSHeapTotalSize', 'Nodes', 'JSEventListeners', 'Documents', 'LayoutObjects'];
    return {
      memory: Object.fromEntries(metrics.filter((one) => wanted.includes(one.name)).map((one) => [one.name, one.value])),
    };
  } catch {
    return {};
  }
}

/** Every question the app put to the player in this run, as the transcript prints it (scen198's described: "Whom does
 * Garrow Venn strike?" answered with its first choice, his ally Brakka, and no trace of the question in the transcript). */
const asks: { at: string; text: string }[] = [];
/** The seat's latest line, which a question about it is answered from. */
let seatLine = '';
/** The campaign whose fight's tokens are noted after each combat turn. */
let tokenCampaign: string | null = null;

/**
 * Every combatant's token square after a combat turn (scen198's described, 2026-12-13: AI combatants "dashed" short of a
 * foe they had closed on the round before, and nothing kept where anyone stood; Zephyrex VTT asked for the squares).
 */
async function notePositions(page: Page): Promise<void> {
  if (tokenCampaign === null) return;
  const at = new Date().toISOString();
  try {
    const fights = await api<{ encounters?: { id: string; status?: string }[] }>(
      page,
      'GET',
      `encounter?campaign_id=${tokenCampaign}&limit=1000`,
    );
    const running = (fights.encounters ?? []).filter((one) => one.status === 'running').at(-1);
    if (running === undefined) return;
    const fighters = await api<{
      combatants?: {
        name?: string | null;
        person_id?: string | null;
        scene_token_id?: string | null;
        is_defeated?: boolean;
        disposition?: string | null;
        hostile_to?: string | null;
      }[];
    }>(page, 'GET', `combatant?encounter_id=${running.id}&limit=100`);
    // Each one's side as the VTT holds it, foes by name (scen198's described: Brannoc's hostility left out the seat,
    // Garrow Venn, and no record showed when).
    const named = new Map((fighters.combatants ?? []).map((one) => [one.person_id ?? '', one.name ?? '?']));
    const foes = (raw: string | null | undefined): string => {
      try {
        const ids = JSON.parse(raw ?? '[]') as unknown;
        return Array.isArray(ids) ? ids.map((id) => named.get(String(id)) ?? String(id).slice(0, 8)).join(', ') : '';
      } catch {
        return '';
      }
    };
    const squares = await Promise.all(
      (fighters.combatants ?? []).map(async (one) => {
        if (!one.scene_token_id) return `${one.name ?? '?'} (no token)`;
        const token = await api<{ scene_token?: { x?: number; y?: number } }>(
          page,
          'GET',
          `scene_token/${one.scene_token_id}`,
        ).catch(() => ({ scene_token: undefined }));
        const where = token.scene_token ? `${token.scene_token.x},${token.scene_token.y}` : '?';
        const side = `${one.disposition ?? '?'}${foes(one.hostile_to) ? ` vs ${foes(one.hostile_to)}` : ''}`;
        return `${one.name ?? '?'}${one.is_defeated ? ' (down)' : ''} ${where} [${side}]`;
      }),
    );
    asks.push({ at, text: `[${at.slice(11, 19)}]   POS ${running.id.slice(0, 8)}: ${squares.join('; ')}` });
  } catch {
    // A read that fails notes nothing; the play goes on.
  }
}

/** Answers an open dialog: the option the seat's line names when one does, else the first, and notes it either way. */
async function answerDialog(page: Page): Promise<void> {
  const dialog = page.getByRole('dialog');
  if (!(await dialog.isVisible().catch(() => false))) return;
  const text = ((await dialog.innerText().catch(() => '')) || '').trim();
  const buttons = dialog.getByRole('button');
  const labels = (await buttons.allInnerTexts().catch(() => [] as string[])).map((one) => one.trim());
  const said = seatLine.toLowerCase();
  const words = (label: string) =>
    label
      .toLowerCase()
      .split(/[^\p{L}'-]+/u)
      .filter((word) => word.length >= 4);
  const named = labels.findIndex(
    (label) => label !== '' && (said.includes(label.toLowerCase()) || words(label).some((word) => said.includes(word))),
  );
  const pick = named >= 0 ? named : 0;
  asks.push({
    at: new Date().toISOString(),
    text:
      `[${new Date().toISOString().slice(11, 19)}]   ASK ${text.split('\n')[0] ?? ''} [${labels.filter(Boolean).join('; ')}] ` +
      `→ ${labels[pick] ?? '?'}${named >= 0 ? " (named in the seat's line)" : " (FIRST TAKEN: the seat's line names none of them)"}`,
  });
  // A dialog can close by itself (build89's suite, The Vaults Under Grimstone Keep: gone before the click, which then
  // waited out the 10 minutes): a short try.
  await buttons
    .nth(pick)
    .click({ timeout: 5000 })
    .catch(() => undefined);
}

async function settled(page: Page): Promise<void> {
  const deadline = Date.now() + TURN;
  let last = -1;
  let still = 0;
  while (Date.now() < deadline) {
    await answerDialog(page);
    const writing = await page.getByRole('button', { name: 'Stop the reply' }).count();
    const busy = await page.locator('[aria-busy="true"]').count();
    const count = await page.getByRole('article').count();
    still = writing === 0 && busy === 0 && count === last ? still + 1 : 0;
    if (still >= 6) return;
    last = count;
    await page.waitForTimeout(2000);
  }
  throw new Error('The round never settled');
}

async function calls(page: Page, chatId: string): Promise<Call[]> {
  const found: Call[] = [];
  for (let offset = 0; offset < 5000; offset += 500) {
    const page_ = await api<{ decision_calls: Call[]; pagination?: { has_more?: boolean } }>(
      page,
      'GET',
      `decision_call?chat_id=${chatId}&offset=${offset}&limit=500`,
    );
    found.push(...page_.decision_calls);
    // The server says whether there is a next page (the build83 suite, 2026-11-27: a chat of exactly 500 calls
    // asked for offset 500, and an empty range is answered 416).
    if (page_.pagination?.has_more !== true || page_.decision_calls.length < 500) break;
  }
  return found;
}

/** The answer a call gave its one question of interest, as a string, with the expected option's margin. */
function answerOf(call: Call, key: string, expected: string): { got: string; margin: number | null } {
  // A roll is decided by its gate first, as the app does: the turn's kind (contract decide_roll.gate_kinds), no roll
  // for an ordinary kind or one below decide_certainty "needs_roll: gate". The "which test" answer is filled in either
  // way, so it means nothing then.
  if (key === 'roll' && call.answers.gate !== undefined) {
    const gate = call.answers.gate;
    if (gate === null) return { got: '(no answer)', margin: null };
    const sure = typeof gate.probability === 'number' ? gate.probability : 1;
    const ordinary: readonly string[] = RPG_CONTRACT.decide_roll.gate_ordinary;
    if (ordinary.includes(String(gate.choice)) || sure < RPG_CONTRACT.decide_certainty['needs_roll: gate'])
      return { got: 'No roll', margin: null };
  }
  const answer = call.answers[key];
  // A sure, unordinary gate with no test asked after it is no roll: the app asks "which test" only of an actor with
  // tests to roll (the Tavern Start matrix, 2026-12-03: an NPC's gate "reading someone's motives", no test question,
  // reported as "(no answer)").
  if (key === 'roll' && call.answers.gate && (answer === null || answer === undefined))
    return { got: 'No roll', margin: null };
  if (answer === null || answer === undefined) return { got: '(no answer)', margin: null };
  if (typeof answer.choice === 'string') {
    const scores = answer.scores ?? {};
    const mine = scores[expected];
    const top = typeof answer.probability === 'number' ? answer.probability : null;
    return { got: answer.choice, margin: typeof mine === 'number' && top !== null ? top - mine : null };
  }
  if (typeof answer.probability === 'number') return { got: answer.probability >= 0.5 ? 'ambiguous' : 'none', margin: null };
  return { got: JSON.stringify(answer), margin: null };
}

async function replays(page: Page, call: Call, key: string, expected: string, then?: Call): Promise<string[]> {
  try {
    const again = async (id: string) =>
      (
        await api<{ decision_replay: { replays: (Call['answers'] | null)[] } }>(page, 'POST', 'ai_chat/decision_replay', {
          decision_replay: { decision_call_id: id, times: 3 },
        })
      ).decision_replay.replays;
    // A roll decided in two calls (the gate, then which test) is replayed as both, each pair merged as the verdict's
    // call was (scen106: the gate call replayed alone read every rolled test as "No roll", three times over).
    const first = await again(call.id);
    const second = then === undefined ? [] : await again(then.id);
    return first.map((one, at) => {
      if (one === null) return '(no answer)';
      const more = second[at];
      return answerOf({ ...call, answers: { ...one, ...(more ?? {}) } }, key, expected).got;
    });
  } catch (error) {
    return [`(replay unavailable: ${String(error).slice(0, 80)})`];
  }
}

/** The turn's calls held to its expectations. */
async function judge(
  page: Page,
  turn: Turn,
  made: Call[],
  seatId: string | null,
  asked: boolean,
  seatName: string | null = null,
  // How many fights the VTT opened during the turn (null: not read): Combat: start is judged by it.
  fightsBegun: number | null = null,
): Promise<Verdict[]> {
  const verdicts: Verdict[] = [];
  // A failed try (a timeout) is retried as its own record: only the calls that answered are judged; a turn whose every
  // try failed reads as not asked (the scenario suite, 2026-11-25: a 12 s timeout, then "no fight", was scored a miss).
  const of = (purpose: string) =>
    made.filter((call) => call.purpose === purpose && call.status !== 'running' && call.status !== 'failed');
  for (const [purpose, expected] of Object.entries(turn.expect)) {
    // A story check's question, "story_check: <key>": every check of the turn that asked it must answer `expected`, or
    // be below the check's certainty (no flag is raised then); none asked is a pass (the operator, 2026-12-13: "Your
    // continuity checks are broken": place_time read lines in a tavern against Halloway House, inventory read a coat).
    if (purpose.startsWith('story_check: ')) {
      const key = purpose.slice('story_check: '.length);
      const checks = of('story_check').filter((call) => call.questions.some((q) => q.key === key));
      if (checks.length === 0) {
        verdicts.push({
          purpose,
          expected,
          got: 'not asked',
          ok: true,
          call_id: null,
          margin: null,
          replays: [],
          state: '',
        });
        continue;
      }
      for (const call of checks) {
        const { got, margin } = answerOf(call, key, expected);
        const sure = call.answers[key]?.probability;
        const ok = got === expected || (typeof sure === 'number' && sure < RPG_CONTRACT.story_checks.certainty);
        verdicts.push({ purpose, expected, got, ok, call_id: call.id, margin, replays: [], state: call.state });
      }
      continue;
    }
    if (purpose === 'clarify') {
      const got = asked ? 'ambiguous' : 'none';
      const call = of('clarify')[0] ?? null;
      verdicts.push({
        purpose,
        expected,
        got,
        ok: got === expected,
        call_id: call?.id ?? null,
        margin: null,
        replays: got !== expected && call !== null ? await replays(page, call, 'ambiguous', expected) : [],
        state: call?.state ?? '',
      });
      continue;
    }
    if (purpose === 'needs_roll') {
      // The seat's own line's roll, by the actor its gate names (the Tavern Start matrix, 2026-12-03: Pell's turn was
      // judged on Fennick's and Mags's lines' calls). In the GM's seat, the GM's line has others act: the turn's last.
      const rolls = of('needs_roll');
      // The seat's gate call ("what <seat> does or says"), then its own test call ("<seat>'s line call for"): the test
      // is asked in a second call once the gate says roll, so the gate call alone read as "No roll" while the roll was
      // made (build97's Maelis run: "threatening", then Charisma, rolled at 03:53:08).
      const ofSeat = (one: (typeof rolls)[number]) =>
        seatName === null ||
        one.questions.some((q) => {
          const asked = q.instructions ?? '';
          // A stated attempt is asked its test straight ("<seat> is attempting ..."): scen190's open-the-box was read
          // as never asked.
          return (
            asked.includes(`what ${seatName} `) ||
            asked.includes(`${seatName}'s line`) ||
            asked.includes(`${seatName} is attempting`)
          );
        });
      const mine = rolls.filter(ofSeat);
      let gateAt = -1;
      mine.forEach((one, at) => {
        if (one.questions.some((q) => q.key === 'gate')) gateAt = at;
      });
      const testAfter =
        gateAt >= 0 ? mine.slice(gateAt + 1).find((one) => one.questions.some((q) => q.key === 'roll')) : undefined;
      const lastCall = mine.at(-1) ?? null;
      const call =
        gateAt >= 0 && testAfter !== undefined
          ? { ...mine[gateAt], answers: { ...mine[gateAt].answers, ...testAfter.answers } }
          : gateAt >= 0
            ? mine[gateAt]
            : lastCall;
      if (call === null) {
        verdicts.push({
          purpose,
          expected,
          got: 'not asked',
          ok: expected === 'none',
          call_id: null,
          margin: null,
          replays: [],
          state: '',
          note: expected === 'none' ? undefined : 'no needs_roll call at all: the gate or the round never asked',
        });
        continue;
      }
      const { got, margin } = answerOf(call, 'roll', expected);
      const ok =
        expected === 'any'
          ? got !== 'No roll' && got !== '(no answer)'
          : expected === 'none'
            ? got === 'No roll'
            : got.toLowerCase() === expected.toLowerCase();
      verdicts.push({
        purpose,
        expected,
        got,
        ok,
        call_id: call.id,
        margin,
        replays: ok ? [] : await replays(page, call, 'roll', expected, gateAt >= 0 ? testAfter : undefined),
        state: call.state,
      });
      continue;
    }
    if (purpose === 'map_step') {
      // The turn's own call: the one asked over this turn's words, else the first of the seat's (scen189, 2026-12-12:
      // to-the-customs-house's move, decided after its turn closed, was judged as creep-past-the-watchman's).
      const seats = of('map_step').filter((one) => seatId !== null && one.questions.some((q) => q.key === seatId));
      const own = (one: Call) =>
        turn.items.some((item) => {
          const words = item.text.trim().slice(0, 60);
          const texts = [one.state, ...one.questions.map((q) => q.instructions ?? '')];
          return words !== '' && texts.some((text) => text.includes(words));
        });
      const call = seats.find(own) ?? seats[0] ?? null;
      if (call === null || seatId === null) {
        verdicts.push({
          purpose,
          expected,
          got: 'not asked',
          ok: expected === 'stay',
          call_id: null,
          margin: null,
          replays: [],
          state: '',
        });
        continue;
      }
      const raw = answerOf(call, seatId, expected);
      // A move below decide_certainty "map_step: move" is a stay, as the app does (scen189, 2026-12-12: read-ysolde's
      // "Harrowgate Customs House" at 0.62 was scored a move while the seat stayed at the Lantern).
      const sureness = call.answers[seatId]?.probability;
      // Unless the mover's own line names the place (MapStep.names_place; scen190's to-the-customs-house).
      const asked = call.questions.find((q) => q.key === seatId)?.instructions ?? '';
      const unsure =
        !raw.got.startsWith('Stay') &&
        typeof sureness === 'number' &&
        sureness < RPG_CONTRACT.decide_certainty['map_step: move'] &&
        !namesPlace(asked, raw.got);
      const decided = unsure ? { got: `Stay (${raw.got} at ${sureness.toFixed(2)})`, margin: raw.margin } : raw;
      // Judged by the world, never by the decider's answer alone (docs/TESTING.md: checks read the wiki): where the
      // seat's person is once the turn is done, beside where this call found them (its "Stay at" option). scen198's
      // to-the-customs-house was scored a stay while the seat had gone there (the line named the place), and a move
      // back to the Lantern later in the same round went unscored.
      const before = (Object.keys(call.answers[seatId]?.scores ?? {}).find((one) => one.startsWith('Stay at ')) ?? '')
        .slice('Stay at '.length)
        .split(', in ')[0];
      const now = await seatPlaceName(page, seatId);
      const ok = expected === 'stay' ? now === before : now === expected;
      const got = `${decided.got}; the seat is at ${now ?? 'no place'}`;
      const margin = decided.margin;
      verdicts.push({
        purpose,
        expected,
        got,
        ok,
        call_id: call.id,
        margin,
        replays: ok ? [] : await replays(page, call, seatId, expected),
        state: call.state,
      });
      continue;
    }
    // A choice purpose with one question: Combat: start (fight), npc_needed (npc), next_turn (next).
    const key =
      purpose === 'Combat: start' ? 'fight' : purpose === 'npc_needed' ? 'npc' : (of(purpose)[0]?.questions[0]?.key ?? '');
    const found = of(purpose);
    if (found.length === 0) {
      const quiet = expected === 'no fight' || expected === 'none';
      verdicts.push({ purpose, expected, got: 'not asked', ok: quiet, call_id: null, margin: null, replays: [], state: '' });
      continue;
    }
    for (const call of found) {
      const answered = answerOf(call, key, expected);
      const { margin } = answered;
      // A fight is judged by the VTT, never by the decider's answer alone (docs/TESTING.md: checks read the VTT):
      // scen198's crude-at-the-bar, ooc-dawn and to-the-customs-house were scored as fights started on 0.52-0.53
      // answers, under decide_certainty's bar, where the VTT opened none.
      const world = purpose === 'Combat: start' && fightsBegun !== null;
      const begun = world && fightsBegun > 0;
      const got = world ? `${answered.got}; ${begun ? 'the VTT opened a fight' : 'the VTT opened no fight'}` : answered.got;
      const ok = world
        ? begun === (expected !== 'no fight')
        : expected === 'none'
          ? /^(none|no one|nobody)/i.test(got)
          : got === expected;
      verdicts.push({
        purpose,
        expected,
        got,
        ok,
        call_id: call.id,
        margin,
        replays: ok ? [] : await replays(page, call, key, expected),
        state: call.state,
      });
    }
  }
  return verdicts;
}

/** The names of what a person carries now, from the wiki (entity_inventory → item_instance → item). */
async function carriedBy(page: Page, personId: string): Promise<string[]> {
  const rows = (answer: unknown): Record<string, unknown>[] =>
    (Object.values(Object(answer)).find((value) => Array.isArray(value)) as Record<string, unknown>[] | undefined) ?? [];
  const one = (answer: unknown): Record<string, unknown> =>
    (Object.values(Object(answer)).find((value) => value !== null && typeof value === 'object' && !Array.isArray(value)) as
      Record<string, unknown> | undefined) ?? {};
  const held = rows(await api<unknown>(page, 'GET', `entity_inventory?target_entity_id=${personId}&limit=200`));
  const names: string[] = [];
  for (const row of held) {
    const instance = one(await api<unknown>(page, 'GET', `item_instance/${String(row.item_instance_id)}`));
    const item = one(await api<unknown>(page, 'GET', `item/${String(instance.item_id)}`));
    if (typeof item.name === 'string') names.push(item.name);
  }
  return names;
}

/** The campaign's fights in the VTT, by id. */
async function campaignFights(page: Page, campaignId: string): Promise<Set<string>> {
  const rows =
    (
      await api<{ encounters?: { id?: string }[] }>(page, 'GET', `encounter?campaign_id=${campaignId}&limit=1000`).catch(
        () => ({ encounters: [] }),
      )
    ).encounters ?? [];
  return new Set(rows.map((one) => String(one.id ?? '')).filter((id) => id !== ''));
}

/** The name of the place the seat's person is at in the wiki, or null. */
async function seatPlaceName(page: Page, seatId: string): Promise<string | null> {
  const seat = await api<{ person: { location_id?: string | null } }>(page, 'GET', `person/${seatId}`);
  const at = seat.person.location_id ?? null;
  if (at === null) return null;
  return (await api<{ location: { name: string } }>(page, 'GET', `location/${at}`)).location.name;
}

/** The campaign's locations called `name` (case aside), and whether the seat's person is at one of them. */
async function placeMade(page: Page, campaignId: string, name: string, seatId: string | null) {
  const rows = await api<{ locations: { id: string; name: string }[] }>(
    page,
    'GET',
    `location?campaign_id=${campaignId}&limit=500`,
  );
  const found = rows.locations.filter((one) => one.name.trim().toLowerCase() === name.trim().toLowerCase());
  const seat =
    seatId === null ? null : await api<{ person: { location_id?: string | null } }>(page, 'GET', `person/${seatId}`);
  const at = seat?.person.location_id ?? null;
  return { count: found.length, seatThere: at !== null && found.some((one) => one.id === at) };
}

/** Takes a seat as a person would (the seat switch), and holds continuity: the same chat, nothing of the story
 * lost, the seat shown and recorded as taken. What it found goes in the report. */
async function switchSeat(page: Page, chatId: string, seat: string, people: { id: string; name: string }[]) {
  // Each line by its message id (build86's re-run, 2026-11-28: by its text, a line counted as lost when its label landed
  // or a name read differently from the new seat, with the line itself still there); its text goes in the report.
  const lines = () =>
    page.getByRole('article').evaluateAll((articles) =>
      articles.map((one) => ({
        id: one.getAttribute('data-message-id') ?? '',
        text: (one.textContent ?? '').replace(/\s+/g, ' ').trim(),
      })),
    );
  // Read once nothing is being written: a narration still streaming is on the page but not yet saved, and a seat
  // switch ends the round it belongs to (run105e's down-the-silverrun, 2026-12-08: a streaming line, the narrator
  // echoing "Ansel Brook has not acted yet this round", was read as a story line the switch lost; no such row was
  // ever saved).
  await settled(page);
  const before = await lines();
  const gm = seat.toUpperCase() === 'GM';
  await page.getByRole('button', { name: /^Your seat:/ }).click();
  if (gm) await page.getByRole('button', { name: 'The GM' }).click();
  else {
    await page.getByLabel('Find a character').fill(seat);
    await page
      .getByRole('list', { name: 'Seats' })
      .getByRole('button', { name: new RegExp(seat) })
      .first()
      .click();
  }
  const shown = `Your seat: ${gm ? 'the GM' : seat}`;
  // Settled first: the seat switch sits in the line queue, which gives way to Stop while anything is written, and a
  // seat taken can set the page working (build89's suite, The Masquerade Job: busy past the 60 s, the switch hidden).
  await settled(page);
  await expect(page.getByRole('button', { name: shown })).toBeVisible({ timeout: 60_000 });
  const after = await lines();
  const plays = await api<{ campaign_plays: { chat_id: string; playing_id: string | null }[] }>(
    page,
    'GET',
    `campaign_play?chat_id=${chatId}&limit=5`,
  );
  const playing = plays.campaign_plays.find((one) => one.chat_id === chatId)?.playing_id ?? null;
  const wanted = gm ? null : (people.find((one) => one.name === seat)?.id ?? 'unknown');
  const kept = new Set(after.map((line) => line.id));
  const lost = before.filter((line) => !kept.has(line.id)).map((line) => line.text);
  return {
    seat,
    same_chat: page.url().endsWith(chatId),
    shown: true,
    recorded: playing === wanted,
    lines_before: before.length,
    lines_after: after.length,
    lost: lost.slice(0, 5),
  };
}

/**
 * A new character built as a person builds one (run101's the-tavern-start-new, 2026-12-05: the suite never opened the
 * builder, so Rook Fallow had no sheet and nothing to fight with): the Context panel's character sheet, each creation
 * choice (the one named in the script, else the first offered), then the ability scores by the standard array, highest
 * first. Every choice is then read back from the builder.
 */
async function buildNew(page: Page, personId: string, build: Record<string, string> = {}) {
  const sheet = page.getByRole('button', { name: 'Character sheet' });
  // Opened only where shut: the panel and its sections toggle.
  const opened = !(await sheet.isVisible().catch(() => false));
  if (opened) await page.getByRole('button', { name: 'Context', exact: true }).click();
  await expect(sheet).toBeVisible({ timeout: 30_000 });
  if ((await sheet.getAttribute('aria-expanded')) !== 'true') await sheet.click();
  const creation = page.getByRole('region', { name: 'Character creation' });
  await expect(creation).toBeVisible({ timeout: 60_000 });
  // A choice can open the next (a class its subclass): chosen one at a time until none is left open.
  for (let round = 0; round < 16; round += 1) {
    const open = creation.locator('select:not([disabled])').filter({ has: page.locator('option[value=""]:checked') });
    if ((await open.count()) === 0) break;
    // Held by its id: the open-choice filter stops matching it once chosen, so the wait below needs it by name
    // (run105b, the-tavern-start-new: the last pick, species, left nothing for the filtered locator to find).
    const id = (await open.first().getAttribute('id')) ?? '';
    const select = id ? creation.locator(`select[id="${id}"]`) : open.first();
    const kind = id.replace(/^creation-/, '');
    const offered = await select
      .locator('option')
      .evaluateAll((options) =>
        options.map((one) => ({ value: (one as HTMLOptionElement).value, name: one.textContent ?? '' })),
      );
    const named = build[kind];
    const pick =
      offered.find((one) => one.value !== '' && named !== undefined && one.name === named) ??
      offered.find((one) => one.value !== '');
    expect(pick, `the builder offers a ${kind}`).toBeDefined();
    if (named !== undefined) expect(pick?.name, `the builder offers the ${kind} ${named}`).toBe(named);
    await select.selectOption(pick?.value ?? '');
    await expect(select).toBeEnabled({ timeout: 60_000 });
  }
  const scores = page.getByRole('region', { name: 'Ability scores' });
  const save = scores.getByRole('button', { name: 'Save scores' });
  if (await save.isVisible().catch(() => false)) {
    const selects = scores.locator('select');
    for (let index = 0; index < (await selects.count()); index += 1) {
      const highest = await selects
        .nth(index)
        .locator('option')
        .evaluateAll((options) => options.map((one) => (one as HTMLOptionElement).value).find((value) => value !== ''));
      await selects.nth(index).selectOption(highest ?? '');
    }
    await save.click();
    // Saved when the builder holds every score: the form stays open to the campaign's GM, who may set them again, and
    // the suite's account starts the campaign, so is its GM (run105e's the-tavern-start-new, 2026-12-08: the scores were
    // saved, and the wait for the form to close timed out).
    await expect
      .poll(
        async () =>
          (
            await api<{ builder: { abilities: { score: number | null }[] } }>(page, 'POST', 'builder/options', {
              options: { person_id: personId },
            })
          ).builder.abilities.every((one) => one.score !== null),
        { message: "the new character's ability scores are saved", timeout: 60_000 },
      )
      .toBe(true);
  }
  const read = await api<{ builder: { steps: { choices: { kind: string; chosen: { name: string } | null }[] }[] } }>(
    page,
    'POST',
    'builder/choices',
    { choices: { person_id: personId } },
  );
  const unchosen = read.builder.steps.flatMap((step) => step.choices).filter((choice) => choice.chosen === null);
  expect(
    unchosen.map((choice) => choice.kind),
    'every creation choice of the new character is made',
  ).toEqual([]);
  if (opened) await page.getByRole('button', { name: 'Context', exact: true }).click();
  return read.builder.steps.flatMap((step) => step.choices).map((choice) => `${choice.kind}: ${choice.chosen?.name}`);
}

/** The map after a turn (the operator, 2026-11-25: "MAPS ARE STILL FUCKING BROKEN"): the campaign's current scene,
 * whether it has its art, and whether any two tokens share a square. Reported per turn; two on one square fails. */
async function mapState(page: Page, campaignId: string) {
  const scene = (
    await api<{ scene: { id: string; name: string } | null }>(page, 'POST', 'scene/current', {
      current: { campaign_id: campaignId },
    })
  ).scene;
  if (scene === null) return { scene: null, art: false, tokens: 0, stacked: [] as string[] };
  // The scene as this player sees it, with each token's place (scene/{id}/tokens says who is on it, not where: build78's
  // first run read every square as NaN and called six tokens stacked).
  const view = (
    await api<{
      view: {
        name: string | null;
        grid_size: number;
        background_url?: string | null;
        tokens: { name: string | null; x: number; y: number }[];
      };
    }>(page, 'POST', `scene/${scene.id}/view`, { view: {} })
  ).view;
  const grid = view.grid_size || 100;
  const at = new Map<string, string[]>();
  for (const one of view.tokens) {
    const square = `${Math.floor(one.x / grid)},${Math.floor(one.y / grid)}`;
    at.set(square, [...(at.get(square) ?? []), one.name ?? 'unnamed']);
  }
  const stacked = [...at.values()].filter((names) => names.length > 1).map((names) => names.join(' + '));
  return { scene: view.name ?? scene.name, art: Boolean(view.background_url), tokens: view.tokens.length, stacked };
}

/**
 * The run's whole transcript for a reader (docs/TESTING.md, *Reading every transcript*): every saved line on every
 * branch, in the order it was written, with its speaker, channel and parent, and every decision the models made, with
 * the options they scored, between the lines it came between. Then the script's turns with what each expected. Written
 * pass or fail, so a run that died mid-way is read too (the operator, 2026-12-13: "if you don't read the chat logs how
 * do you expect to find decision model or continuity problems?").
 */
async function writeTranscript(
  page: Page,
  chatId: string,
  out: string,
  head: string,
  turns: { step: string; sent: Item[]; why?: string; verdicts: Verdict[]; elsewhere?: string[] }[],
): Promise<void> {
  const chat = await api<{ chat: { campaign_id?: string | null } }>(page, 'GET', `chat/${chatId}`);
  const people = chat.chat.campaign_id
    ? await api<{ persons: { id: string; name: string }[] }>(
        page,
        'GET',
        `person?campaign_id=${chat.chat.campaign_id}&limit=500`,
      )
    : { persons: [] };
  const nameOf = new Map(people.persons.map((one) => [one.id, one.name]));
  const rows = await api<{
    chat_messages: {
      id: string;
      parent_id: string | null;
      role: string;
      speaker_character_id: string | null;
      swipes: string[];
      swipe_index: number | null;
      channel: string | null;
      created_at: string;
      flags?: { kind: string; note: string }[] | null;
    }[];
  }>(page, 'GET', `chat_message?chat_id=${chatId}&limit=1000`);
  const decided = await calls(page, chatId);
  const short = (id: string | null) => (id === null ? '-' : id.slice(0, 8));
  const entries: { at: string; text: string }[] = [
    ...rows.chat_messages.map((row) => {
      const who =
        row.speaker_character_id === null ? row.role : (nameOf.get(row.speaker_character_id) ?? row.speaker_character_id);
      const swipe = row.swipes.length > 1 ? ` swipe ${(row.swipe_index ?? 0) + 1}/${row.swipes.length}` : '';
      const text = row.swipes[row.swipe_index ?? 0] ?? '';
      // What the checks found in the line, so the audit reads which lines were flagged (scen198's audit could not tell:
      // the transcript showed no flag at all).
      const flagged = (row.flags ?? []).map((one) => `\n  FLAG ${one.kind}: ${one.note}`).join('');
      return {
        at: row.created_at,
        text: `[${row.created_at.slice(11, 19)}] LINE ${short(row.id)} ← ${short(row.parent_id)} | ${row.channel ?? '?'} | ${who}${swipe}\n${text}${flagged}`,
      };
    }),
    ...asks,
    ...decided.map((call) => {
      const answers = Object.entries(call.answers)
        .map(([key, answer]) => {
          if (answer === null) return `${key}: (no answer)`;
          const scores = Object.entries(answer.scores ?? {})
            .sort((a, b) => b[1] - a[1])
            .slice(0, 4)
            .map(([option, score]) => `${option} ${score.toFixed(2)}`)
            .join('; ');
          return `${key}: ${answer.choice ?? answer.probability ?? '?'}${scores ? ` [${scores}]` : ''}`;
        })
        .join(' | ');
      return {
        at: call.created_at,
        text: `[${call.created_at.slice(11, 19)}]   DECIDE ${call.purpose} (on ${short(call.message_id)}, ${call.status}): ${answers}`,
      };
    }),
  ].sort((a, b) => a.at.localeCompare(b.at));
  const plan = turns.map(
    (turn) =>
      `- ${turn.step}: ${turn.sent.map((item) => `${item.kind}: ${item.text}`).join(' / ')}\n  why: ${turn.why ?? ''}\n  ` +
      `decisions: ${turn.verdicts.map((one) => `${one.purpose} expected ${one.expected}, got ${one.got}${one.ok ? '' : ' ✗'}`).join('; ')}` +
      (turn.elsewhere && turn.elsewhere.length > 0 ? `\n  elsewhere: ${turn.elsewhere.join('; ')}` : ''),
  );
  writeFileSync(
    out,
    `${head}\n\n## The turns played\n\n${plan.join('\n')}\n\n## Everything saved and decided\n\n${entries.map((one) => one.text).join('\n\n')}\n`,
  );
}

/** The run in progress, for its transcript once the test ends, pass or fail. */
let running: {
  report: { chat: string; scenario: string; seat: string; turns: Parameters<typeof writeTranscript>[4] };
  out: string;
} | null = null;

test.afterEach(async ({ page }) => {
  const run = running;
  running = null;
  if (run === null || run.report.chat === '') return;
  try {
    await writeTranscript(
      page,
      run.report.chat,
      run.out,
      `# ${run.report.scenario}, seat ${run.report.seat}, chat ${run.report.chat}`,
      run.report.turns,
    );
  } catch (error) {
    console.log(`transcript not written: ${String(error)}`);
  }
});

for (const [slug, script] of scripts) {
  test(`${script.scenario}: a complete run, every turn's decisions held to their expectations`, async ({
    page,
  }, testInfo) => {
    test.setTimeout((script.turns.length + 4) * TURN);
    const out = testInfo.outputPath(`scenario-${slug}.json`);
    mkdirSync(dirname(out), { recursive: true });
    // Every AI-chat request as the browser saw it (a trace never records a turn's stream: the build82 suite,
    // 2026-11-26, left no record of why a saved turn never showed): start, response, end or failure, each timed.
    const netLog = testInfo.outputPath('ai-chat-network.log');
    const note = (line: string) => appendFileSync(netLog, `${new Date().toISOString().slice(11, 23)} ${line}\n`);
    const short = (url: string) => url.replace(/^.*\/v1\//, '');
    // The line checks too (scen198's described, 2026-12-13: 27 s after each combat line went unrecorded, spent in
    // /v1/story_check and its carry read).
    const watched = (url: string) =>
      (url.includes('/ai_chat/') && !url.includes('/ai_chat/processing')) || url.includes('/v1/story_check');
    page.on('request', (request) => {
      if (watched(request.url())) note(`START ${request.method()} ${short(request.url())}`);
    });
    page.on('response', (response) => {
      if (!watched(response.url())) return;
      note(`HEADERS ${response.status()} ${short(response.url())}`);
      if (response.url().includes('/ai_chat/combat_turn') && response.status() === 200) void notePositions(page);
      // What each fight call decided, and why (scen200's Tavern Start, 2026-12-14: the seat's kick came back
      // "matches nothing" and no record said which reason the server gave).
      if (/\/ai_chat\/combat_(turn|check)/.test(response.url()) && response.status() === 200)
        void response
          .text()
          .then((text) => note(`OUTCOME ${short(response.url())} ${text.replace(/\s+/g, ' ').slice(0, 600)}`))
          .catch(() => note(`OUTCOME ${short(response.url())} unread`));
      // A refusal's why (suite90, 2026-11-30: a status_line 422 left no trace of which check refused it).
      if (response.status() >= 400)
        void response
          .text()
          .then((text) =>
            note(
              `REFUSED ${response.status()} ${short(response.url())} sent=${(response.request().postData() ?? '').slice(0, 300)} got=${text.slice(0, 500)}`,
            ),
          )
          .catch(() => undefined);
    });
    // The chat's line list as each read returned it (run100's described, 2026-12-05: rows a server turn saved stayed
    // off the page for 50-100 s; nothing recorded whether the reads were slow or returned without them).
    const lineList = (url: string) => /\/v1\/chat_message\?/.test(url);
    page.on('response', (response) => {
      if (!lineList(response.url()) || response.request().method() !== 'GET') return;
      const timing = response.request().timing();
      void response
        .json()
        .then((body: { chat_messages?: { id?: string }[]; pagination?: { next_cursor?: string | null } }) => {
          const rows = body.chat_messages ?? [];
          note(
            `LINES ${response.status()} ${Math.round(timing.responseEnd)}ms ${short(response.url()).slice(0, 120)} rows=${rows.length} last=${rows
              .slice(-4)
              .map((row) => (row.id ?? '').slice(0, 8))
              .join(',')} next=${(body.pagination?.next_cursor ?? '').slice(0, 8)}`,
          );
        })
        .catch(() => note(`LINES ${response.status()} ${short(response.url()).slice(0, 120)} unread`));
    });
    page.on('requestfinished', (request) => {
      if (watched(request.url())) note(`FINISHED ${short(request.url())}`);
    });
    page.on('requestfailed', (request) => {
      if (watched(request.url())) note(`FAILED ${short(request.url())} ${request.failure()?.errorText ?? ''}`);
    });
    page.on('console', (message) => note(`CONSOLE ${message.type()} ${message.text().slice(0, 300)}`));
    page.on('pageerror', (error) => note(`PAGEERROR ${error.message.slice(0, 300)}`));
    // What the renderer itself sends and receives, by the DevTools protocol (nothing in the page can hide a
    // request from it): each AI-chat request's start, response, data arriving, end or failure.
    const cdp = await page.context().newCDPSession(page);
    await cdp.send('Network.enable');
    const cdpUrls = new Map<string, string>();
    cdp.on('Network.requestWillBeSent', (event) => {
      if (!watched(event.request.url)) return;
      cdpUrls.set(event.requestId, short(event.request.url).slice(0, 80));
      note(`CDP START ${event.request.method} ${short(event.request.url).slice(0, 80)}`);
    });
    cdp.on('Network.responseReceived', (event) => {
      const url = cdpUrls.get(event.requestId);
      if (url !== undefined) note(`CDP HEADERS ${event.response.status} ${url}`);
    });
    const dataSeen = new Set<string>();
    cdp.on('Network.dataReceived', (event) => {
      const url = cdpUrls.get(event.requestId);
      if (url !== undefined && url.includes('turn_stream') && !dataSeen.has(event.requestId)) {
        dataSeen.add(event.requestId);
        note(`CDP FIRST DATA ${url}`);
      }
    });
    cdp.on('Network.loadingFinished', (event) => {
      const url = cdpUrls.get(event.requestId);
      if (url !== undefined) note(`CDP FINISHED ${url}`);
    });
    cdp.on('Network.loadingFailed', (event) => {
      const url = cdpUrls.get(event.requestId);
      if (url !== undefined) note(`CDP FAILED ${event.errorText} ${event.canceled === true ? 'canceled' : ''} ${url}`);
    });
    const report: {
      scenario: string;
      seat: string;
      chat: string;
      started: string;
      turns: {
        step: string;
        sent: Item[];
        why?: string;
        lines: string[];
        verdicts: Verdict[];
        /** The turn's saved lines' faults (storyFaults). */
        faults?: ReturnType<typeof storyFaults>;
        /** Who spoke or acted this turn from a place the seat is not (the wiki's own places). */
        elsewhere?: string[];
        at: string;
        seat?: Awaited<ReturnType<typeof switchSeat>>;
        map?: Awaited<ReturnType<typeof mapState>>;
        /** The page's own weight after the turn (CDP Performance metrics), to find what grows until the tab dies. */
        memory?: Record<string, number>;
      }[];
      summary?: Record<string, number>;
      /** A new character's builder picks ("species: Half-Orc"), as read back from the builder. */
      built?: string[];
    } = { scenario: script.scenario, seat: script.seat, chat: '', started: new Date().toISOString(), turns: [] };
    const save = () => writeFileSync(out, JSON.stringify(report, null, 2));

    await signIn(page);
    await page.goto('/campaigns');
    await page
      .getByRole('button', {
        name: new RegExp(`^Start a campaign of ${script.scenario.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}`),
      })
      .first()
      .click({ timeout: 60_000 });
    await expect(page.getByRole('button', { name: 'Start the campaign' })).toBeVisible({ timeout: 60_000 });
    // The play style (the operator, 2026-12-02: combat only in rules as written; few rolls in narrative): the scripts
    // were written for rules as written, so that unless one names another.
    const modes: Record<string, RegExp> = { mechanical: /Rules as written/, narrative: /^Narrative/, hybrid: /^Hybrid/ };
    await page.getByRole('radio', { name: modes[script.mode ?? 'mechanical'] ?? /Rules as written/ }).click();
    const start = script.start;
    const asGm = start !== undefined && 'seat' in start;
    if (asGm) await page.getByRole('radio', { name: /The GM/ }).click();
    else {
      await page.getByRole('radio', { name: /A character/ }).click();
      if (start !== undefined && 'make' in start) {
        // A character made at start, played from the first line (CampaignStart's Make your own).
        const kinds = { new: /New character/, described: /Describe them/, freeform: /Freeform character/ };
        await page.getByRole('group', { name: 'Make your own' }).getByRole('button', { name: kinds[start.make] }).click();
        await page.getByLabel('Their name').fill(start.name);
        if (start.make === 'described') await page.getByLabel('Who they are').fill(start.concept ?? '');
      } else {
        await page.getByLabel('Find a character').fill(script.seat);
        await page
          .getByRole('group', { name: 'Characters to play' })
          .getByRole('button', { name: new RegExp(script.seat) })
          .first()
          .click();
      }
    }
    await page.getByRole('button', { name: 'Start the campaign' }).click();
    await expect(page).toHaveURL(/\/play\/[\w-]+$/, { timeout: 15 * 60_000 });
    report.chat = page.url().split('/').pop() ?? '';
    running = { report, out: testInfo.outputPath(`transcript-${slug}.md`) };
    await expect(page.getByRole('button', { name: `Your seat: ${asGm ? 'the GM' : script.seat}` })).toBeVisible({
      timeout: 120_000,
    });
    await settled(page);
    save();
    const chat = await api<{ chat: { campaign_id: string; character_ids: string[] } }>(page, 'GET', `chat/${report.chat}`);
    tokenCampaign = chat.chat.campaign_id;
    const people = await api<{ persons: { id: string; name: string }[] }>(
      page,
      'GET',
      `person?campaign_id=${chat.chat.campaign_id}&limit=200`,
    );
    // The start's cast is the playthrough's own people (the operator, 2026-11-27: three prod starts of The Tavern Start
    // were given a party from six other scenarios, and the suite had no check that would have said so).
    const own = new Set(people.persons.map((one) => one.id));
    expect(
      chat.chat.character_ids.filter((id) => !own.has(id)),
      'every member of the start cast is of the playthrough',
    ).toEqual([]);
    let seatId = asGm ? null : (people.persons.find((one) => one.name === script.seat)?.id ?? null);
    // A new character has no sheet until the builder is filled: filled before the first line, as a person would.
    if (start !== undefined && 'make' in start && start.make === 'new' && seatId !== null) {
      report.built = await buildNew(page, seatId, start.build);
      save();
    }
    // Every character the person played this run: their lines are the seat's, wherever a fork is judged.
    const played = new Set<string>(seatId === null ? [] : [seatId]);

    // The seat's own line of each step (the first new line of its turn), for the forks to edit.
    const seatLines = new Map<string, string>();
    // The campaign's persons as of the last turn, to tell who a turn made (made_person).
    const knownPersons = new Set<string>(people.persons.map((one) => one.id));
    const articleIds = () =>
      page.getByRole('article').evaluateAll((articles) => articles.map((one) => one.getAttribute('data-message-id') ?? ''));
    const playTurn = async (turn: Turn, branch: string) => {
      // A seat switch first, its continuity held: the same chat, nothing lost, the seat recorded.
      const switched = turn.seat === undefined ? undefined : await switchSeat(page, report.chat, turn.seat, people.persons);
      if (switched !== undefined) {
        // The seat's own location is what map_step moves from now on (none in the GM's seat).
        seatId =
          turn.seat?.toUpperCase() === 'GM' ? null : (people.persons.find((one) => one.name === turn.seat)?.id ?? null);
        if (seatId !== null) played.add(seatId);
        expect(switched.same_chat, `the seat switch to ${turn.seat} kept the chat`).toBe(true);
        expect(switched.lost, `the seat switch to ${turn.seat} lost no story line`).toEqual([]);
        expect(switched.recorded, `the seat switch to ${turn.seat} is recorded as the play`).toBe(true);
      }
      const seen = new Set((await calls(page, report.chat)).map((call) => call.id));
      const fightsBeforeTurn = await campaignFights(page, chat.chat.campaign_id);
      const shownBefore = new Set(await articleIds());
      // The lines this turn added, by message id: a count moved with earlier lines labelled into more articles (build89's
      // suite, The Cult Beneath Ravensgate's ooc-darkvision: judged 2 s after its question was saved, no answer yet).
      const added = async () => new Set((await articleIds()).filter((id) => id !== '' && !shownBefore.has(id))).size;
      seatLine = turn.items.map((item) => item.text).join(' ');
      for (const item of turn.items) await queue(page, item.kind, item.text);
      await page.getByRole('button', { name: /^Send/ }).click();
      // The GM's question (clarify) opens a dialog while the turn is worked out: noted, then answered first choice.
      let asked = false;
      // Out of game too: the question and the GM's answer (build89's suite, The Haunted Manor's ooc-diary: a 5 s wait,
      // then judged before the answer came).
      await expect
        .poll(
          async () => {
            if (
              await page
                .getByRole('dialog')
                .isVisible()
                .catch(() => false)
            ) {
              asked = true;
              await answerDialog(page);
            }
            return added();
          },
          { timeout: TURN, intervals: [2000] },
        )
        // The seat's own line and the story's answer to it (the build80 run, 2026-11-26: the seat's line alone
        // passed this, and the turn was judged while the story, queued on a busy tier, was still to come).
        .toBeGreaterThan(1);
      await settled(page);
      const made = (await calls(page, report.chat)).filter((call) => !seen.has(call.id));
      const seatName = seatId === null ? null : (people.persons.find((one) => one.id === seatId)?.name ?? null);
      const begunInTurn = [...(await campaignFights(page, chat.chat.campaign_id))].filter(
        (id) => !fightsBeforeTurn.has(id),
      ).length;
      const verdicts = await judge(page, turn, made, seatId, asked, seatName, begunInTurn);
      const map = await mapState(page, chat.chat.campaign_id).catch(() => undefined);
      if (map !== undefined) expect(map.stacked, `${turn.step}: no two tokens on one square`).toEqual([]);
      const shown = await page.getByRole('article').evaluateAll((articles) =>
        articles.map((one) => ({
          id: one.getAttribute('data-message-id') ?? '',
          text: (one.textContent ?? '').replace(/\s+/g, ' ').trim(),
        })),
      );
      // This turn's lines: those of the messages it added (a count offset took earlier lines labelled anew).
      const fresh = shown.filter((one) => one.id !== '' && !shownBefore.has(one.id));
      const told = fresh.map((one) => one.text);
      if (fresh[0] !== undefined) seatLines.set(turn.step, fresh[0].id);
      // The turn's saved lines held to every fault met in play (storyFaults; the operator, 2026-12-11: "go back to just
      // running tavern start until it is PERFECT"): each fault recorded, and any fails the run once the turn is kept.
      const rows = await api<{
        chat_messages: {
          id: string;
          role: string;
          speaker_character_id: string | null;
          swipes: string[];
          swipe_index: number | null;
          channel: string | null;
        }[];
      }>(page, 'GET', `chat_message?chat_id=${report.chat}&limit=1000`);
      // Read again each turn: someone the story brought in (the barkeep) is a person of the campaign from then on.
      const castNow = await api<{ persons: { id: string; name: string; description?: string | null }[] }>(
        page,
        'GET',
        `person?campaign_id=${chat.chat.campaign_id}&limit=200`,
      );
      const nameOf = new Map(castNow.persons.map((one) => [one.id, one.name]));
      const textOf = (row: { swipes: string[]; swipe_index: number | null }) => row.swipes[row.swipe_index ?? 0] ?? '';
      const freshIds = new Set(fresh.map((one) => one.id));
      const faults = storyFaults(
        rows.chat_messages
          .filter((row) => freshIds.has(row.id))
          .map((row) => ({
            id: row.id,
            role: row.role,
            speaker: row.speaker_character_id === null ? null : (nameOf.get(row.speaker_character_id) ?? null),
            text: textOf(row),
            channel: row.channel,
          })),
        seatName,
        castNow.persons.map((one) => one.name),
        rows.chat_messages.filter((row) => !freshIds.has(row.id)).map(textOf),
        // What the story calls each person before their name is known (scen203: the mate's act credited to Brannoc).
        Object.fromEntries(castNow.persons.map((one) => [one.name, one.description ?? ''])),
      );
      // Every roll says first what it is for and what each outcome brings, then acts on the one it came to (the
      // operator's Missing Merchant feedback, 2026-12-12: say what is being rolled for and why; state the outcomes,
      // success, failure, a natural 1 and a natural 20, before the roll, then act on them).
      const turnRolls = rows.chat_messages.filter((row) => freshIds.has(row.id) && row.channel === 'roll').map(textOf);
      const unstated = turnRolls.flatMap((line, index) => {
        const roller = /^(.+?): [^.\n]+?\. Rolled \d+/u.exec(line)?.[1];
        if (roller === undefined) return [];
        const stated = turnRolls
          .slice(0, index)
          .some(
            (one) =>
              one.startsWith(`${roller} tries to `) &&
              /\bSuccess\b/u.test(one) &&
              /\bFailure: /u.test(one) &&
              /\b(?:A natural 1|A roll of 100): /u.test(one) &&
              /\b(?:A natural 20|A roll of 1): /u.test(one),
          );
        return stated && / As stated: /u.test(line) ? [] : [line];
      });
      expect.soft(unstated, `${turn.step}: every roll states its purpose and outcomes first, then follows them`).toEqual([]);
      // Everyone who speaks or acts is where the seat is, read from the wiki itself, not the app's own presence (the
      // operator, 2026-12-13: "I just left the scene, went somewhere else alone ... and Mira shouted at me"; the
      // suite's checks had reused the app's guards and so shared their blind spots).
      const elsewhere: string[] = [];
      if (seatId !== null) {
        const placeOf = async (id: string) =>
          (await api<{ person: { location_id?: string | null } }>(page, 'GET', `person/${id}`)).person.location_id ?? null;
        const seatAt = await placeOf(seatId);
        const speakers = [
          ...new Set(
            rows.chat_messages
              .filter((row) => freshIds.has(row.id) && row.role === 'character' && row.channel === 'ic')
              .map((row) => row.speaker_character_id)
              .filter((id): id is string => id !== null && id !== seatId),
          ),
        ];
        for (const id of speakers) {
          const at = await placeOf(id);
          if (seatAt !== null && at !== null && at !== seatAt) elsewhere.push(nameOf.get(id) ?? id);
        }
      }
      expect.soft(elsewhere, `${turn.step}: no one speaks or acts from somewhere the seat is not`).toEqual([]);
      // Just in time: who the turn made, what the seat now carries, and who is or isn't with the seat, all read from
      // the wiki (the operator, 2026-12-13: party splits, chaos, just-in-time characters, locations and items).
      const madeNames = castNow.persons.filter((one) => !knownPersons.has(one.id)).map((one) => one.name);
      for (const one of castNow.persons) knownPersons.add(one.id);
      if (turn.made_person !== undefined) {
        const words = turn.made_person.toLowerCase().split('|');
        expect
          .soft(
            madeNames.some((name) => words.some((word) => name.toLowerCase().includes(word))),
            `${turn.step}: ${turn.made_person} made a person (made: ${madeNames.join(', ') || 'none'})`,
          )
          .toBe(true);
      }
      if (turn.made_item !== undefined && seatId !== null) {
        const carried = await carriedBy(page, seatId);
        const words = turn.made_item.toLowerCase().split('|');
        expect
          .soft(
            carried.some((name) => words.some((word) => name.toLowerCase().includes(word))),
            `${turn.step}: the seat carries ${turn.made_item} (carries: ${carried.join(', ') || 'nothing'})`,
          )
          .toBe(true);
      }
      if ((turn.together !== undefined || turn.apart !== undefined) && seatId !== null) {
        const placeOf = async (id: string) =>
          (await api<{ person: { location_id?: string | null } }>(page, 'GET', `person/${id}`)).person.location_id ?? null;
        const seatAt = await placeOf(seatId);
        const idOf = (name: string) => castNow.persons.find((one) => one.name === name)?.id;
        for (const name of turn.together ?? []) {
          const id = idOf(name);
          expect
            .soft(id !== undefined && (await placeOf(id)) === seatAt, `${turn.step}: ${name} is with the seat`)
            .toBe(true);
        }
        for (const name of turn.apart ?? []) {
          const id = idOf(name);
          expect
            .soft(id !== undefined && (await placeOf(id)) !== seatAt, `${turn.step}: ${name} is not with the seat`)
            .toBe(true);
        }
      }
      report.turns.push({
        step: branch === '' ? turn.step : `${branch}: ${turn.step}`,
        sent: turn.items,
        why: turn.why,
        lines: told,
        verdicts,
        faults,
        ...(elsewhere.length === 0 ? {} : { elsewhere }),
        at: new Date().toISOString(),
        ...(switched === undefined ? {} : { seat: switched }),
        ...(map === undefined ? {} : { map }),
        ...(await weight(page)),
      });
      save();
      // The story answered: something besides the seat's own line (2026-11-26: every story turn failed on a dead model
      // tier for hours, and the suite passed on its decisions alone, the narration and everything after it missing).
      expect(told.length, `${turn.step}: the story answered the line`).toBeGreaterThan(1);
      expect.soft(faults, `${turn.step}: the story's lines carry no fault`).toEqual([]);
      if (turn.made_place !== undefined) {
        const place = await placeMade(page, chat.chat.campaign_id, turn.made_place, seatId);
        expect.soft(place.count, `${turn.step}: ${turn.made_place} is one location`).toBe(1);
        expect.soft(place.seatThere, `${turn.step}: the seat is at ${turn.made_place}`).toBe(true);
      }
    };
    for (const turn of script.turns) await playTurn(turn, '');

    // A thumbs up is taken back by a second tap (the operator, 2026-12-13: "I can't undo a thumbs up by tapping
    // again").
    {
      const markable = page.getByRole('article').filter({ has: page.getByRole('button', { name: 'Good reply' }) });
      const id = (await markable.count()) > 0 ? await markable.last().getAttribute('data-message-id') : null;
      if (id !== null) {
        const line = page.locator(`article[data-message-id="${id}"]`);
        const marks = async () =>
          (await api<{ message_feedbacks: unknown[] }>(page, 'GET', `message_feedback?chat_id=${report.chat}`))
            .message_feedbacks.length;
        const before = await marks();
        await line.hover();
        await line.getByRole('button', { name: 'Good reply' }).click();
        const soft = expect.configure({ soft: true });
        await soft.poll(marks, { message: 'a thumbs up is saved' }).toBe(before + 1);
        await line.hover();
        await line.getByRole('button', { name: 'Marked good; tap to undo' }).click();
        await soft.poll(marks, { message: 'a second tap takes the thumbs up back' }).toBe(before);
        await expect.soft(line.getByRole('button', { name: 'Good reply' })).toBeVisible();
      }
    }

    // The fork points: each from the main line's seat line at its step, through the page's own edit-and-redo.
    // The page follows the newest branch at every split, so a fork point's line may be off the page: the last fork's
    // own branch, or a story check's rewrite saved beside a line (build90's suite: both lanes stopped at their second
    // fork, the main line paged back but a later rewrite's branch shown). The path to the line is walked instead: the
    // first shown line off that path is paged to its sibling until the line is shown.
    const showLine = async (target: string, name: string) => {
      const rows = await api<{ chat_messages: { id: string; parent_id: string | null }[] }>(
        page,
        'GET',
        `chat_message?chat_id=${report.chat}&limit=1000`,
      );
      const parentOf = new Map(rows.chat_messages.map((row) => [row.id, row.parent_id]));
      const path = new Set<string>();
      for (let id: string | null | undefined = target; id; id = parentOf.get(id)) path.add(id);
      for (let step = 0; step < 40; step += 1) {
        const ids = await articleIds();
        if (ids.includes(target)) return;
        const off = ids.find((id) => id !== '' && !path.has(id));
        if (off === undefined) break;
        const article = page.locator(`article[data-message-id="${off}"]`);
        await article.scrollIntoViewIfNeeded();
        await article.hover();
        const back = article.getByRole('button', { name: 'Previous branch' });
        const next = article.getByRole('button', { name: 'Next branch' });
        if ((await back.count()) > 0 && (await back.isEnabled())) await back.click();
        else if ((await next.count()) > 0 && (await next.isEnabled())) await next.click();
        else break;
        await expect.poll(async () => (await articleIds()).includes(off), { timeout: 15_000 }).toBe(false);
      }
      await expect
        .poll(async () => (await articleIds()).includes(target), {
          timeout: 60_000,
          message: `${name}: the main line is shown again`,
        })
        .toBe(true);
    };
    // The single playthrough runs the main line alone (docs/TESTING.md, "A single playthrough first": its forks wait for
    // the matrix; scen199, 2026-12-14, ran all six and its fights inherited every branch's people).
    const forks = process.env.NO_FORKS === '1' ? [] : (script.forks ?? []);
    for (const fork of forks) {
      const at = seatLines.get(fork.at);
      expect(at, `${fork.name}: the main line's seat line at ${fork.at} is known`).toBeDefined();
      await showLine(String(at), fork.name);
      const article = page.locator(`article[data-message-id="${at}"]`);
      await article.scrollIntoViewIfNeeded();
      await article.hover();
      // A fork branches the chat, but the VTT's fight is the campaign's: one left open by the last branch is ended first.
      const open = (
        await api<{ encounter?: { id?: string; status?: string } | null }>(page, 'POST', 'encounter/current', {
          current: { campaign_id: chat.chat.campaign_id },
        }).catch(() => ({ encounter: null }))
      ).encounter;
      if (open?.id && open.status === 'running') {
        await api(page, 'POST', `encounter/${open.id}/end`, { control: {} });
      }
      const seen = new Set((await calls(page, report.chat)).map((call) => call.id));
      // The campaign's fights before this branch, so the one it starts is told from them even when it is over before
      // it is read (run105b: the fork's own round played its NPCs' turns and ended the fight, brannoc's jealous fork
      // with Tobin down, before the check read the current fight).
      const fights = async (): Promise<{ id?: string; status?: string }[]> =>
        (
          await api<{ encounters?: { id?: string; status?: string }[] }>(
            page,
            'GET',
            `encounter?campaign_id=${chat.chat.campaign_id}&limit=1000`,
          ).catch(() => ({ encounters: [] }))
        ).encounters ?? [];
      const fightsBefore = new Set((await fights()).map((one) => one.id));
      const atIndex = (await articleIds()).indexOf(String(at));
      await article.getByRole('button', { name: 'Edit' }).click();
      seatLine = fork.line;
      await article.getByLabel('Edit message').fill(fork.line);
      await article.getByRole('button', { name: 'Save and redo from here' }).click();
      // The branch shows from the copy on: a new line where the old one was, then the story's answer to it.
      await expect
        .poll(
          async () => {
            const now = await articleIds();
            return now[atIndex] !== at && now.length > atIndex + 1 ? 'branched' : 'waiting';
          },
          { timeout: TURN, intervals: [2000], message: `${fork.name}: the fork's round answered` },
        )
        .toBe('branched');
      await settled(page);
      const made = (await calls(page, report.chat)).filter((call) => !seen.has(call.id));
      const forkTurn: Turn = {
        step: `${fork.name}: ${fork.at}`,
        items: [{ kind: 'Do', text: fork.line }],
        expect: fork.expect ?? {},
      };
      const forkSeat = seatId === null ? null : (people.persons.find((one) => one.id === seatId)?.name ?? null);
      const begunInFork = [...(await campaignFights(page, chat.chat.campaign_id))].filter(
        (id) => !fightsBefore.has(id),
      ).length;
      const verdicts = await judge(page, forkTurn, made, seatId, false, forkSeat, begunInFork);
      const ids = await articleIds();
      report.turns.push({
        step: forkTurn.step,
        sent: forkTurn.items,
        why: fork.why,
        lines: [],
        verdicts,
        at: new Date().toISOString(),
      });
      save();
      if (fork.made_place !== undefined) {
        const place = await placeMade(page, chat.chat.campaign_id, fork.made_place, seatId);
        expect.soft(place.count, `${fork.name}: ${fork.made_place} is one location`).toBe(1);
        expect.soft(place.seatThere, `${fork.name}: the seat is at ${fork.made_place}`).toBe(true);
      }
      if (ids[atIndex]) seatLines.set(forkTurn.step, ids[atIndex]);
      for (const turn of fork.turns ?? []) await playTurn(turn, fork.name);
      if (fork.combat !== undefined) {
        // The fight this branch started, played to its end through the VTT (the operator: "fully simulated").
        type Encounter = {
          id?: string;
          status?: string;
          round?: number;
          combatants?: { name?: string; is_defeated?: boolean }[];
        };
        const current = async (): Promise<Encounter> =>
          (
            await api<{ encounter?: Encounter | null }>(page, 'POST', 'encounter/current', {
              current: { campaign_id: chat.chat.campaign_id },
            }).catch(() => ({ encounter: null }))
          ).encounter ?? {};
        const rounds = fork.combat.rounds ?? 12;
        // The VTT starts the fight in steps (setup, initiative, start): its status is read until it runs, never once
        // straight after the turn settles (run98, the-tavern-start-brannoc's jealous fork: started 09:33:21, read
        // 2 s later in setup, running at 09:33:45).
        await expect
          .poll(async () => (await current()).status, { timeout: 180_000, intervals: [3000] })
          .toBe('running')
          .catch(() => undefined);
        let fought = await current();
        if (fought.status !== 'running') {
          // Begun and already over in the fork's own round: that fight, read back by its id.
          const begun = (await fights()).find((one) => one.id !== undefined && !fightsBefore.has(one.id));
          if (begun?.id && begun.status === 'ended') {
            const ended = await api<{ encounter?: Encounter | null }>(page, 'GET', `encounter/${begun.id}/order`).catch(
              () => ({ encounter: null }),
            );
            if (ended.encounter) fought = ended.encounter;
          }
        }
        expect(['running', 'ended'], `${fork.name}: the fork starts a fight`).toContain(fought.status);
        // An ended fight is no longer current: it is read back by its id for who went down.
        let last = fought;
        for (let round = 0; round < rounds && fought.status === 'running'; round += 1) {
          await playTurn(
            { step: `combat round ${round + 1}`, items: [{ kind: 'Do', text: fork.combat.line }], expect: {} },
            fork.name,
          );
          fought = await current();
          if (fought.status === 'running') last = fought;
        }
        if (fought.status !== 'running' && last.id !== undefined) {
          const ended = await api<{ encounter?: Encounter | null }>(page, 'GET', `encounter/${last.id}/order`).catch(() => ({
            encounter: null,
          }));
          if (ended.encounter) fought = last = ended.encounter;
        }
        const down = (last.combatants ?? []).filter((one) => one.is_defeated === true).map((one) => one.name ?? '');
        report.turns.push({
          step: `${fork.name}: the fight's end`,
          sent: [],
          lines: [`status ${fought.status ?? 'none'}, round ${fought.round ?? '?'}, down: ${down.join(', ')}`],
          verdicts: [],
          at: new Date().toISOString(),
        });
        save();
        // Soft: a fight still going fails the run, but the forks after it still play (scen195, 2026-12-13: the
        // watchman's fight outlasted its rounds and the-copper-kettle, the fork after it, never ran).
        expect.soft(fought.status, `${fork.name}: the fight ended within ${rounds} rounds`).not.toBe('running');
        expect.soft(down.length, `${fork.name}: the fight ended with someone down`).toBeGreaterThan(0);
      }
    }

    const every = report.turns.flatMap((turn) => turn.verdicts);
    report.summary = {
      turns: report.turns.length,
      checked: every.length,
      matched: every.filter((one) => one.ok).length,
      mismatched: every.filter((one) => !one.ok).length,
      held_on_replay: every.filter((one) => !one.ok && one.replays.length > 0 && one.replays.every((r) => r === one.got))
        .length,
      flipped_on_replay: every.filter((one) => !one.ok && one.replays.some((r) => r !== one.got)).length,
    };
    save();
    // What is never randomness: the person's story never forks. A fork whose branches all open with an AI line is
    // another telling of that moment (a story check's rewrite is saved beside the line it replaces, build86); a fork
    // with the seat's own line on one side is the story splitting under the person (build85's suite, 2026-11-28: the
    // seat's next line forked off a rewrite the page never followed). A fork with the seat's line on every side is a
    // fork point's own edit-and-redo (2026-11-29).
    const rows = await api<{
      chat_messages: {
        id: string;
        parent_id: string | null;
        role: string;
        speaker_character_id: string | null;
        generated?: boolean;
      }[];
    }>(page, 'GET', `chat_message?chat_id=${report.chat}&limit=1000`);
    // A line a model wrote is never the seat's, even in the voice of a character the person played earlier in the run
    // (build94b's suite, The Red Hand Bandits: Dorn's line, written while the seat was Sera, told again beside itself).
    const seat = (row: { role: string; speaker_character_id: string | null; generated?: boolean }) =>
      row.role === 'user' ||
      (row.generated !== true && row.speaker_character_id !== null && played.has(row.speaker_character_id));
    const children = new Map<string, (typeof rows.chat_messages)[number][]>();
    for (const row of rows.chat_messages)
      if (row.parent_id !== null) children.set(row.parent_id, [...(children.get(row.parent_id) ?? []), row]);
    expect(
      [...children.entries()]
        .filter(([, under]) => under.length > 1 && under.some(seat) && !under.every(seat))
        .map(([parent, under]) => `${parent}: ${under.map((row) => `${row.id} (${row.role})`).join(', ')}`),
      "no fork with the seat's own line on one side",
    ).toEqual([]);
  });
}

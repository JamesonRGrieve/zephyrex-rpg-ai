// @vitest-environment node
// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it } from 'vitest';
import cases from '../../../../contract/turn-decision-cases.json';
import type { DecideAnswer } from '~/features/decide/decide';
import {
  type Presence,
  type TurnPick,
  type TurnSeat,
  pauseQuestion,
  presentCast,
  turnPick,
  turnQuestion,
  turnSeat,
  turnState,
} from './turnDecision';

describe('the turn decision cases both twins run', () => {
  it("asks first only whether it is the player's turn or the story goes on (the operator, 2026-12-13)", () => {
    const one = cases.pause_round_case;
    const picks = one.picks as Record<string, TurnPick>;
    expect(pauseQuestion(picks, one.seat as TurnSeat, one.player)).toEqual({ question: one.question, picks: one.options });
    const noPause = Object.fromEntries(Object.entries(picks).filter(([, pick]) => pick.kind !== 'pause'));
    expect(pauseQuestion(noPause, one.seat as TurnSeat, one.player)).toBeNull();
  });
  it.each(cases.seat_cases)('$name', ({ chat_seat: chatSeat, playing, seat }) => {
    expect(turnSeat(chatSeat, playing)).toBe(seat);
  });
  it.each(cases.question_cases)('$name', (one) => {
    const { cast, muted, seated, seat, player, question, picks } = one;
    const reachable = 'reachable' in one ? one.reachable : null;
    const afterPerson = 'after_person' in one ? one.after_person : false;
    const onVox = 'on_vox' in one ? one.on_vox : false;
    expect(turnQuestion(cast, muted, seated, seat as TurnSeat, player, reachable, afterPerson, onVox)).toEqual({
      question,
      picks,
    });
  });
  it.each(cases.presence_cases)('$name', ({ cast, presence, present, vox }) => {
    expect(presentCast(cast, presence as unknown as Presence)).toEqual({ present, vox });
  });
  it.each(cases.pick_cases)('$name', ({ answer, pick }) => {
    expect(turnPick(answer as DecideAnswer | null, cases.pick_picks as Record<string, TurnPick>)).toEqual(pick);
  });
  it('reads the recent story', () => {
    expect(turnState(cases.state_case.lines)).toBe(cases.state_case.state);
    expect(turnState(cases.scene_state_case.lines, cases.scene_state_case.scene)).toBe(cases.scene_state_case.state);
    expect(turnState(cases.empty_scene_state_case.lines, cases.empty_scene_state_case.scene)).toBe(
      cases.empty_scene_state_case.state,
    );
    // A line is labelled once: the narrator's own label off, a line naming its speaker unlabelled (chat 68b3c588).
    expect(turnState(cases.labelled_once_case.lines)).toBe(cases.labelled_once_case.state);
    // The person's own latest line shows past the window (scen199).
    expect(turnState(cases.own_line_case.lines)).toBe(cases.own_line_case.state);
  });
});

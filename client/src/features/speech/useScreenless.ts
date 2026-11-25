// SPDX-License-Identifier: AGPL-3.0-or-later
'use client';
/**
 * Screenless play's loop (the operator, 2026-11-25: "one of my testers is functionally blind. Once the campaign starts
 * it should speak the campaign, and on the users turn it should listen and then parse, and repeat"), as phases so
 * the person is never asked over a reply still being written or read:
 *   reading  → the story so far (or the last round) is being read; once nothing is read for a moment, prompt;
 *   prompt   → "Your turn." then listening;
 *   sorting  → the phrase heard is sorted (sortTurn) and read back;
 *   sent     → the turn was sent; waiting for its round to start;
 *   round    → the round runs; when it ends, reading again (its new lines are read aloud by autoplay);
 *   paused   → "stop listening"; a key resumes.
 * Everything that speaks, listens, sorts or sends is passed in, so the loop is tested with fakes.
 */
import { useCallback, useEffect, useRef, useState } from 'react';
import { readBack, SCREENLESS_HELP, spokenCommand } from './screenless';

export type ScreenlessPhase = 'off' | 'reading' | 'prompt' | 'listening' | 'sorting' | 'sent' | 'round' | 'paused';

export interface ScreenlessDeps {
  enabled: boolean;
  /** The round (a reply, the AI party, the GM) is under way. */
  roundRunning: boolean;
  /** Whether anything is being read aloud right now. */
  reading: () => boolean;
  /** Bumped whenever a reading ends, so the loop looks again. */
  readingDone: number;
  /** The narrator says a line; `done` once it has been said. */
  say: (text: string, done: () => void) => void;
  /** Listens for one phrase ("" when nothing was heard); returns a stop. */
  listen: (heard: (text: string) => void) => () => void;
  /** A phrase sorted into items (voice_turn); [] when it couldn't be. */
  sortTurn: (phrase: string) => Promise<readonly { kind: string; text: string }[]>;
  /** Sends the sorted turn (or the phrase as one action when it wasn't sorted). */
  send: (phrase: string, items: readonly { kind: string; text: string }[]) => void;
  /** Reads the last round again. */
  repeat: () => void;
  /** How long nothing must be read, after a round, before the person is asked (the reading starting late). */
  settleMs?: number;
}

export function useScreenless(deps: ScreenlessDeps): { phase: ScreenlessPhase } {
  const [phase, setPhase] = useState<ScreenlessPhase>(deps.enabled ? 'reading' : 'off');
  const latest = useRef(deps);
  useEffect(() => {
    latest.current = deps;
  });
  const settle = deps.settleMs ?? 1500;
  // What follows from the props is set as they change (React's adjust-state-while-rendering pattern, no effect):
  // turned on or off; a sent turn's round starting; a round ending, back to reading what it wrote.
  const [wasEnabled, setWasEnabled] = useState(deps.enabled);
  if (wasEnabled !== deps.enabled) {
    setWasEnabled(deps.enabled);
    setPhase(deps.enabled ? 'reading' : 'off');
  } else if (phase === 'sent' && deps.roundRunning) setPhase('round');
  else if (phase === 'round' && !deps.roundRunning) setPhase('reading');

  const heard = useCallback(async (text: string) => {
    const now = latest.current;
    if (text.trim() === '') {
      setPhase('prompt');
      return;
    }
    const command = spokenCommand(text);
    if (command === 'repeat') {
      setPhase('reading');
      now.repeat();
      return;
    }
    if (command === 'stop') {
      setPhase('paused');
      now.say('Listening off. Press any key to listen again.', () => undefined);
      return;
    }
    if (command === 'help') {
      now.say(SCREENLESS_HELP, () => setPhase('prompt'));
      return;
    }
    setPhase('sorting');
    const items = await now.sortTurn(text).catch(() => []);
    const told = items.length === 0 ? [{ kind: 'do', text }] : items;
    now.say(readBack(told), () => {
      setPhase('sent');
      latest.current.send(text, items);
    });
  }, []);

  // Reading: once nothing has been read for a moment (and no round runs), it's the person's turn.
  useEffect(() => {
    if (phase !== 'reading' || deps.roundRunning) return;
    const timer = setTimeout(() => {
      if (!latest.current.reading() && !latest.current.roundRunning) setPhase('prompt');
    }, settle);
    return () => clearTimeout(timer);
  }, [phase, deps.roundRunning, deps.readingDone, settle]);

  // Prompt: "Your turn." then one phrase heard. The listener is kept apart from the phase, so moving on to listening
  // never stops it; turning the mode off, pausing or leaving does.
  const stopListening = useRef<() => void>(() => undefined);
  useEffect(() => {
    if (phase !== 'prompt') return;
    let gone = false;
    latest.current.say('Your turn.', () => {
      if (gone) return;
      setPhase('listening');
      stopListening.current = latest.current.listen((text) => void heard(text));
    });
    return () => {
      gone = true;
    };
  }, [phase, heard]);
  useEffect(() => {
    if (phase === 'off' || phase === 'paused') stopListening.current();
  }, [phase]);
  useEffect(() => () => stopListening.current(), []);

  // Paused: any key listens again.
  useEffect(() => {
    if (phase !== 'paused') return;
    const resume = () => setPhase('prompt');
    window.addEventListener('keydown', resume);
    return () => window.removeEventListener('keydown', resume);
  }, [phase]);

  return { phase };
}

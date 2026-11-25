// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * Screenless play (the operator, 2026-11-25: "one of my testers is functionally blind. Once the campaign starts it
 * should speak the campaign, and on the users turn it should listen and then parse, and repeat"): the spoken
 * commands it hears, the read-back of a sorted turn, and a one-shot listener.
 */

export type SpokenCommand = 'repeat' | 'stop' | 'help';

/** A phrase that is a command, not a turn: "repeat", "stop listening", "help". */
export function spokenCommand(text: string): SpokenCommand | null {
  const said = text
    .toLowerCase()
    .replace(/[^\p{L}\s']/gu, ' ')
    .replace(/\s+/g, ' ')
    .trim();
  if (/^(?:repeat|repeat that|say that again|again|what happened)$/.test(said)) return 'repeat';
  if (/^(?:stop listening|stop|pause|quiet)$/.test(said)) return 'stop';
  if (/^(?:help|what can i say|commands)$/.test(said)) return 'help';
  return null;
}

/** What the person is told was understood, before it's sent: "You do: …. You say: “…”. To the GM: …". */
export function readBack(items: readonly { kind: string; text: string }[]): string {
  return items
    .map((item) =>
      item.kind === 'say'
        ? `You say: ${item.text}`
        : item.kind === 'do'
          ? `You ${item.text.replace(/^(\w+?)s\b/, '$1')}`
          : item.kind === 'ooc'
            ? `To the GM: ${item.text}`
            : `Narration: ${item.text}`,
    )
    .join('. ')
    .replace(/\.\.+/g, '.');
}

export const SCREENLESS_HELP =
  'On your turn, say what your character says and does, or ask the GM. Say repeat to hear the last round again, or stop listening to pause.';

interface OneShot {
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  onresult: ((event: { results: ArrayLike<ArrayLike<{ transcript: string }> & { isFinal?: boolean }> }) => void) | null;
  onend: (() => void) | null;
  onerror: (() => void) | null;
  start: () => void;
  stop: () => void;
}

/** Listens for one phrase; `heard` gets its text ("" when nothing was heard). Returns a stop. */
export function listenOnce(heard: (text: string) => void): () => void {
  const Constructor = (Reflect.get(globalThis, 'SpeechRecognition') ?? Reflect.get(globalThis, 'webkitSpeechRecognition')) as
    | (new () => OneShot)
    | undefined;
  if (Constructor === undefined) {
    heard('');
    return () => undefined;
  }
  const listener = new Constructor();
  let text = '';
  let done = false;
  listener.lang = typeof navigator === 'undefined' ? 'en' : navigator.language;
  listener.continuous = false;
  listener.interimResults = false;
  listener.onresult = (event) => {
    text = Array.from(event.results)
      .map((result) => result[0]?.transcript ?? '')
      .join(' ')
      .trim();
  };
  const end = () => {
    if (done) return;
    done = true;
    heard(text);
  };
  listener.onend = end;
  listener.onerror = end;
  listener.start();
  return () => listener.stop();
}

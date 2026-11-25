// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * Whether a line asks the person something (the scenario suite, 2026-11-25, chat 5942a1f3: Hester Crane asked
 * "What did you find in the house?" and the round went on to her again rather than to the person): speech that ends
 * in a question, said to them or to everyone. Then the round is theirs.
 */
import { readLines } from '~/components/play/StructuredLines';

export function asksSeat(text: string, speaker: string, seatName: string | null): boolean {
  if (seatName === null || seatName.trim() === '') return false;
  const lines = readLines(text, [speaker, seatName]) ?? [];
  return lines.some(
    (line) =>
      line.kind === 'say' &&
      line.speaker !== seatName &&
      (line.target === null || line.target.toLowerCase() === seatName.toLowerCase()) &&
      /\?["”’)]*\s*$/u.test(line.text.trim()),
  );
}

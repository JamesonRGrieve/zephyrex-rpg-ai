// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it } from 'vitest';
import { asksSeat } from './askedOfSeat';

// The scenario suite, 2026-11-25 (chat 5942a1f3): Hester's question to the party went unanswered for three more beats.
describe('asksSeat', () => {
  it('is true for a question said to everyone or to the person’s character', () => {
    expect(asksSeat('Hester Crane (to everyone): "What did you find in the house?"', 'Hester Crane', 'Seraphine Dusk')).toBe(true);
    expect(asksSeat('Hester Crane (to Seraphine Dusk): "Did you see her?"', 'Hester Crane', 'Seraphine Dusk')).toBe(true);
  });

  it('is false for a statement, a question to someone else, or the person’s own question', () => {
    expect(asksSeat('Hester Crane (to everyone): "She was cold."', 'Hester Crane', 'Seraphine Dusk')).toBe(false);
    expect(asksSeat('Hester Crane (to Garrow Blackthorn): "Is he with you?"', 'Hester Crane', 'Seraphine Dusk')).toBe(false);
    expect(asksSeat('Hester Crane sets the tea down.', 'Hester Crane', 'Seraphine Dusk')).toBe(false);
    expect(asksSeat('Hester Crane (to everyone): "Why?"', 'Hester Crane', null)).toBe(false);
  });
});

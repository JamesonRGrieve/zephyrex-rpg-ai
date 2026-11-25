// SPDX-License-Identifier: AGPL-3.0-or-later
// @vitest-environment node
import { describe, expect, it } from 'vitest';
import { readBack, spokenCommand } from './screenless';

// The operator, 2026-11-25: "a fully screenless mode, one of my testers is functionally blind".
describe('screenless play', () => {
  it('hears the commands, and anything else as a turn', () => {
    expect(spokenCommand('Repeat.')).toBe('repeat');
    expect(spokenCommand('stop listening')).toBe('stop');
    expect(spokenCommand('Help')).toBe('help');
    expect(spokenCommand('I repeat my question to Hester')).toBeNull();
  });

  it('reads back what it understood, in the person’s own terms', () => {
    expect(
      readBack([
        { kind: 'do', text: 'kneels by the fire' },
        { kind: 'say', text: 'We found her diary.' },
        { kind: 'ooc', text: 'Can I roll insight?' },
      ]),
    ).toBe('You kneel by the fire. You say: We found her diary. To the GM: Can I roll insight?');
  });
});

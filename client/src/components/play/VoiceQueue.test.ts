// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it } from 'vitest';
import { fromVoice } from './LineQueue';

// The operator, 2026-11-25: "A voice input needs to be parsed and then fed to the classification model to rewrite into
// actions, speech and GM."
describe('fromVoice', () => {
  it('queues a sorted spoken turn as Say, Do and Out of game items', () => {
    expect(fromVoice({ kind: 'say', speakerId: 's', targetId: 'h', text: 'We found her diary.' })).toEqual({
      kind: 'say',
      speakerId: 's',
      targetId: 'h',
      text: 'We found her diary.',
    });
    expect(fromVoice({ kind: 'do', speakerId: 's', targetId: null, text: 'kneels by the fire' })).toEqual({
      kind: 'do',
      speakerId: 's',
      targetId: null,
      text: 'kneels by the fire',
    });
    expect(fromVoice({ kind: 'ooc', speakerId: 's', targetId: null, text: 'Can I roll insight?' })).toEqual({
      kind: 'ooc',
      speakerId: null,
      text: 'Can I roll insight?',
    });
  });

  it('gives the GM’s narration to the narrator', () => {
    expect(fromVoice({ kind: 'narrate', speakerId: null, targetId: null, text: 'The fire gutters.' })).toEqual({
      kind: 'do',
      speakerId: null,
      text: 'The fire gutters.',
    });
  });
});

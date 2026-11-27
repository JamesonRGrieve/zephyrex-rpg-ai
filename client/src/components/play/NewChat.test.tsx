// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it } from 'vitest';
import { chatTitle, sheetMayChange } from './NewChat';

describe('chatTitle', () => {
  it('names a chat by its cast', () => {
    expect(chatTitle([{ name: 'Ada' }])).toBe('Chat with Ada');
    expect(chatTitle([{ name: 'Ada' }, { name: 'Bram' }])).toBe('Ada and Bram');
    expect(chatTitle([{ name: 'Ada' }, { name: 'Bram' }, { name: 'Cy' }, { name: 'Di' }])).toBe('Ada, Bram and 2 more');
    expect(chatTitle([])).toBe('Chat with a character');
  });
});

describe('sheetMayChange', () => {
  // The operator, 2026-11-27: "hitting f11 to full screen during loading closes the loading screen".
  it('keeps the sheet while a start is under way, whatever asks it to close', () => {
    expect(sheetMayChange(false, true)).toBe(false);
  });
  it('closes it as asked otherwise, and always opens it', () => {
    expect(sheetMayChange(false, false)).toBe(true);
    expect(sheetMayChange(true, true)).toBe(true);
    expect(sheetMayChange(true, false)).toBe(true);
  });
});

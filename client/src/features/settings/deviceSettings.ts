// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * Settings that belong to this device, not to the person's records: how much the device should do
 * (the tier, docs/SUITE.md Mobile and PWA), whether table talk shows in the story column, and how
 * the chat looks here (A49: its layout, text size and the person's own CSS). Kept in
 * the browser's storage, read through guards: a private window or blocked storage gives the defaults.
 */
import type { DeviceTier } from '~/features/device/tier';
import { type CharacterVoice, DEFAULT_VOICE, voiceFrom } from '~/features/speech/voice';

export type TierChoice = 'auto' | DeviceTier;

export const CHAT_LAYOUTS = ['flat', 'bubbles', 'document'] as const;
export type ChatLayout = (typeof CHAT_LAYOUTS)[number];
export const TEXT_SIZES = ['small', 'normal', 'large', 'larger'] as const;
export type TextSize = (typeof TEXT_SIZES)[number];
/**
 * Voice (the operator, 2026-11-23: "an option to pregenerate voice clips as soon as the canonical text is
 * ready and/or autoplay"): off; prepare, each reply's audio made as soon as it is final, played on a tap
 * with no wait; autoplay, prepared and played in turn.
 */
export const VOICE_MODES = ['off', 'prepare', 'autoplay'] as const;
export type VoiceMode = (typeof VOICE_MODES)[number];

export interface DeviceSettings {
  tier: TierChoice;
  showTableTalk: boolean;
  chatLayout: ChatLayout;
  textSize: TextSize;
  /** Each reply's voice clips: none ahead, prepared when final, or prepared and played (A29). */
  voiceMode: VoiceMode;
  /** Show the speaker's expression sprite on a stage above the composer (A4). */
  showExpressions: boolean;
  /** Translate each reply into this device's language as it is written (A43). */
  autoTranslate: boolean;
  /** The person's own stylesheet over the theme (A49), applied on this device only. */
  customCss: string;
  /** How the narrator and the GM sound when their lines are voice-acted (NPCs have their own). */
  narratorVoice: CharacterVoice;
  /**
   * Screenless play (the operator, 2026-11-25: "one of my testers is functionally blind. Once the campaign starts it
   * should speak the campaign, and on the users turn it should listen and then parse, and repeat"): the story read
   * aloud from its start, then on each of the person's turns a spoken turn is heard, sorted and sent.
   */
  screenless: boolean;
}

/** The most custom CSS kept: a stylesheet, not a store for anything else. */
export const CUSTOM_CSS_LIMIT = 20_000;

/** Custom CSS as kept: a string, cut at the limit. */
export function customCssOf(value: unknown): string {
  return typeof value === 'string' ? value.slice(0, CUSTOM_CSS_LIMIT) : '';
}

export const DEFAULT_DEVICE_SETTINGS: DeviceSettings = {
  tier: 'auto',
  showTableTalk: true,
  chatLayout: 'flat',
  textSize: 'normal',
  voiceMode: 'off',
  showExpressions: true,
  autoTranslate: false,
  customCss: '',
  narratorVoice: DEFAULT_VOICE,
  screenless: false,
};

const oneOf = <T extends string>(options: readonly T[], value: unknown, fallback: T): T =>
  options.includes(value as T) ? (value as T) : fallback;

const KEY = 'rpg-ai:device-settings';
const TIERS: readonly TierChoice[] = ['auto', 'strong', 'standard', 'light'];

/** Settings read back from storage text, every unknown or missing field at its default. */
export function parseDeviceSettings(text: string | null): DeviceSettings {
  let stored: unknown = null;
  try {
    stored = text === null ? null : JSON.parse(text);
  } catch {
    stored = null;
  }
  const tier: unknown = Reflect.get(Object(stored), 'tier');
  const showTableTalk: unknown = Reflect.get(Object(stored), 'showTableTalk');
  return {
    tier: oneOf(TIERS, tier, DEFAULT_DEVICE_SETTINGS.tier),
    showTableTalk: typeof showTableTalk === 'boolean' ? showTableTalk : DEFAULT_DEVICE_SETTINGS.showTableTalk,
    chatLayout: oneOf(CHAT_LAYOUTS, Reflect.get(Object(stored), 'chatLayout'), DEFAULT_DEVICE_SETTINGS.chatLayout),
    textSize: oneOf(TEXT_SIZES, Reflect.get(Object(stored), 'textSize'), DEFAULT_DEVICE_SETTINGS.textSize),
    // The old switch (read each reply aloud) is autoplay.
    voiceMode: oneOf(
      VOICE_MODES,
      Reflect.get(Object(stored), 'voiceMode'),
      Reflect.get(Object(stored), 'readAloud') === true ? 'autoplay' : DEFAULT_DEVICE_SETTINGS.voiceMode,
    ),
    autoTranslate: Reflect.get(Object(stored), 'autoTranslate') === true,
    showExpressions: Reflect.get(Object(stored), 'showExpressions') !== false,
    customCss: customCssOf(Reflect.get(Object(stored), 'customCss')),
    narratorVoice: voiceFrom(Reflect.get(Object(stored), 'narratorVoice')),
    screenless: Reflect.get(Object(stored), 'screenless') === true,
  };
}

export function loadDeviceSettings(storage: Pick<Storage, 'getItem'> | undefined): DeviceSettings {
  try {
    return parseDeviceSettings(storage?.getItem(KEY) ?? null);
  } catch {
    return DEFAULT_DEVICE_SETTINGS;
  }
}

export function saveDeviceSettings(storage: Pick<Storage, 'setItem'> | undefined, settings: DeviceSettings): boolean {
  try {
    storage?.setItem(KEY, JSON.stringify(settings));
    return storage !== undefined;
  } catch {
    return false;
  }
}

/** The tier in force: the person's choice, or what the device measured. */
export function effectiveTier(choice: TierChoice, measured: DeviceTier): DeviceTier {
  return choice === 'auto' ? measured : choice;
}

// SPDX-License-Identifier: AGPL-3.0-or-later
// GET /v1/game_system: the game systems lite knows, its rules packs (lib/vttLite.ts).
import { vtt } from '~/lib/vttLite';

export const { GET } = vtt.gameSystems;

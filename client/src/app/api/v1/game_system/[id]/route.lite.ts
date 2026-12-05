// SPDX-License-Identifier: AGPL-3.0-or-later
// GET /v1/game_system/{id}: one game system, by its pack's slug (lib/vttLite.ts).
import { vtt } from '~/lib/vttLite';

export const { GET } = vtt.gameSystem;

// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * The VTT's lite edition (docs/SUITE.md, Together: rpg-ai composes the VTT), from @zephyrex/vtt-play/lite: game systems
 * and the character sheet, mounted as rpg-ai lite's own routes (app/api/v1/game_system, game_system/[id], dice/sheet),
 * beside the wiki's catch-all. It reads its own open packs and VTT_PACKS_DIRS (a private table's), as the server does.
 */
import { vttLite } from '@zephyrex/vtt-play/lite';

export const vtt = vttLite({});

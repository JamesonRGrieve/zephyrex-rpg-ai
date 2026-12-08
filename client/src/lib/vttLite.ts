// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * The VTT's lite edition (docs/SUITE.md, Together: rpg-ai composes the VTT), from @zephyrex/vtt-play/lite: game
 * systems, the character sheet, the traits store, the builder and combat, mounted as rpg-ai lite's own routes
 * (app/api/v1: game_system, dice/sheet, trait, person_trait, builder/*, encounter, combatant) beside the wiki's
 * catch-all. It reads its own open packs and VTT_PACKS_DIRS (a private table's), as the server does. Its records (the
 * operator, 2026-12-08, qq #92: "Add a lite traits store") are kept in this app's database (prisma/schema/vtt.prisma,
 * the VTT's fragment), each the local owner's.
 */
import { localOwner } from '@zephyrex/lite';
import type { NextRequest } from 'next/server';
import { vttLite } from '@zephyrex/vtt-play/lite';
import { prisma } from '~/lib/prisma';

// The routes are Next's, so each request is a NextRequest; localOwner reads its method and headers (refusing a
// cross-site write).
export const vtt = vttLite({ prisma, ownerOf: (request) => localOwner(request as NextRequest).id });

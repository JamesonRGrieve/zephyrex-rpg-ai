// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * The VTT's lite edition (docs/SUITE.md, Together: rpg-ai composes the VTT), from @zephyrex/vtt-play/lite: game systems,
 * the character sheet and the traits store, mounted as rpg-ai lite's own routes (app/api/v1/game_system,
 * game_system/[id], dice/sheet, trait, person_trait, person_trait/[id]) beside the wiki's catch-all. It reads its own
 * open packs and VTT_PACKS_DIRS (a private table's), as the server does. The traits store (the operator, 2026-12-08,
 * qq #92: "Add a lite traits store") keeps its records in this app's database (prisma/schema/vtt.prisma, the VTT's
 * fragment), each the local owner's.
 */
import { localOwner } from '@zephyrex/lite';
import type { NextRequest } from 'next/server';
import { vttLite } from '@zephyrex/vtt-play/lite';
import { prisma } from '~/lib/prisma';

// The routes are Next's, so each request is a NextRequest; localOwner reads its method and headers (a cross-site write is
// refused).
// The VTT's TraitsPrisma types orderBy as unknown, wider than a generated client's (gate171, TS2322): narrowed here
// until Zephyrex VTT's own type takes the generated client; the client is this app's real one, whose methods it calls.
type TraitsPrisma = NonNullable<Parameters<typeof vttLite>[0]>['prisma'];
export const vtt = vttLite({
  prisma: prisma as unknown as TraitsPrisma,
  ownerOf: (request) => localOwner(request as NextRequest).id,
});

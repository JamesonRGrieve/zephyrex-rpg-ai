// SPDX-License-Identifier: AGPL-3.0-or-later
import { turns } from '~/lib/turns';

// POST /v1/ai_chat/turn: a turn begun on its own, 204 (lib/turns.ts).
export const POST = turns.begin;

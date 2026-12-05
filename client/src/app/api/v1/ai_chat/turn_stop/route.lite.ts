// SPDX-License-Identifier: AGPL-3.0-or-later
import { turns } from '~/lib/turns';

// POST /v1/ai_chat/turn_stop: a chat's running turn interrupted (lib/turns.ts).
export const POST = turns.stop;

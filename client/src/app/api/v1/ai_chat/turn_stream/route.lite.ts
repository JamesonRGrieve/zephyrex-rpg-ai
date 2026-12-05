// SPDX-License-Identifier: AGPL-3.0-or-later
import { turns } from '~/lib/turns';

// GET /v1/ai_chat/turn_stream: a chat's turn followed from `start`, then live (lib/turns.ts).
export const GET = turns.follow;

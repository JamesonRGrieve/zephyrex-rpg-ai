// SPDX-License-Identifier: AGPL-3.0-or-later
// POST /v1/encounter/{id}/next: pass the turn (lib/vttLite.ts).
import { vtt } from '~/lib/vttLite';

export const { POST } = vtt.encounterNext;

// SPDX-License-Identifier: AGPL-3.0-or-later
// POST /v1/encounter/{id}/end: end the fight (lib/vttLite.ts).
import { vtt } from '~/lib/vttLite';

export const { POST } = vtt.encounterEnd;

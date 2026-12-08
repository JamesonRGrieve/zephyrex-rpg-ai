// SPDX-License-Identifier: AGPL-3.0-or-later
// GET /v1/encounter/{id}/order: the encounter in initiative order (lib/vttLite.ts).
import { vtt } from '~/lib/vttLite';

export const { GET } = vtt.encounterOrder;

// SPDX-License-Identifier: AGPL-3.0-or-later
// GET and POST /v1/encounter: a campaign's encounters, and a new one (lib/vttLite.ts).
import { vtt } from '~/lib/vttLite';

export const { GET, POST } = vtt.encounters;

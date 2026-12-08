// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * The VTT's lite traits store mounted in rpg-ai lite (the operator, 2026-12-08, qq #92: "Add a lite traits store"): the
 * srd-5e pack's templates seed on first use and list as the server's /v1/trait does, and a trait for a person the wiki
 * doesn't show is a 404.
 */
import { NextRequest } from 'next/server';
import { describe, expect, it } from 'vitest';
import { GET as getHeld } from '../person_trait/[id]/route.lite';
import { GET as listTraits } from './route.lite';

const call = (path: string) => new NextRequest(`http://localhost/api${path}`, { method: 'GET' });

describe('the lite traits store', () => {
  it("lists the srd-5e pack's characteristics as templates", async () => {
    const answer = await listTraits(call('/v1/trait?game_system_id=srd-5e&kind=characteristic&campaign_id=null'));
    expect(answer.status).toBe(200);
    const body = (await answer.json()) as { traits: { slug: string | null }[] };
    expect(body.traits.map((one) => one.slug)).toContain('dexterity');
  });

  it('answers 404 for a held trait that does not exist', async () => {
    const answer = await getHeld(call('/v1/person_trait/none'), { params: Promise.resolve({ id: 'none' }) });
    expect(answer.status).toBe(404);
  });
});

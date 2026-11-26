// SPDX-License-Identifier: AGPL-3.0-or-later
import type { Meta, StoryObj } from '@storybook/nextjs';
import { expect, within } from 'storybook/test';
import { RequestTimeline } from './RequestTimeline';

const meta: Meta<typeof RequestTimeline> = { title: 'Play/Request timeline', component: RequestTimeline };
export default meta;
type Story = StoryObj<typeof RequestTimeline>;

const at = new Date(2026, 10, 26, 1, 20, 0, 0).getTime();

/** A round: its steps and requests in the order they started, each to the millisecond, one failed and one waiting. */
export const Round: Story = {
  args: {
    entries: [
      { kind: 'step', id: 1, label: 'Checking for a fight', startedAt: at + 5, endedAt: at + 2915 },
      {
        kind: 'request',
        id: 2,
        method: 'POST',
        path: '/api/v1/ai_chat/combat_check',
        dispatchedAt: at,
        headersAt: at + 2903,
        endedAt: at + 2910,
        status: 200,
        error: null,
      },
      {
        kind: 'request',
        id: 3,
        method: 'POST',
        path: '/api/v1/ai_chat/needs_roll',
        dispatchedAt: at + 2920,
        headersAt: at + 3010,
        endedAt: at + 3012,
        status: 502,
        error: null,
      },
      {
        kind: 'request',
        id: 4,
        method: 'POST',
        path: '/api/v1/ai_chat/generate',
        dispatchedAt: at + 3020,
        headersAt: at + 3400,
        endedAt: null,
        status: 200,
        error: null,
      },
    ],
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const rows = within(canvas.getByRole('list', { name: 'Request timeline' })).getAllByRole('listitem');
    // In the order they started: the combat check's request (dispatched first), then its step.
    await expect(rows[0]).toHaveTextContent('01:20:00.000');
    await expect(rows[0]).toHaveTextContent('POST /api/v1/ai_chat/combat_check');
    await expect(rows[0]).toHaveTextContent('headers +2903 ms');
    await expect(rows[1]).toHaveTextContent('Checking for a fight');
    await expect(rows[2]).toHaveTextContent('502');
    await expect(rows[3]).toHaveTextContent('done …');
  },
};

/** Nothing yet. */
export const Empty: Story = {
  args: { entries: [] },
  play: async ({ canvasElement }) => {
    await expect(within(canvasElement).getByText('No requests yet.')).toBeInTheDocument();
  },
};

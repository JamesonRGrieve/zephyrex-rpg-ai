// SPDX-License-Identifier: AGPL-3.0-or-later
import type { Meta, StoryObj } from '@storybook/nextjs';
import { useState } from 'react';
import { expect, userEvent, within } from 'storybook/test';
import { ExtraHeadersField } from './ExtraHeadersField';

function Field({ start }: { start: string }) {
  const [text, setText] = useState(start);
  return <ExtraHeadersField text={text} onChange={setText} />;
}

const meta: Meta<typeof Field> = {
  title: 'Manage/Extra request headers',
  component: Field,
  decorators: [(Story) => <div className='max-w-lg'>{Story()}</div>],
  args: { start: '' },
};
export default meta;
type Story = StoryObj<typeof Field>;

/** A gateway told to pass extra request fields on. */
export const Passthrough: Story = {
  args: { start: '{\n  "x-bf-passthrough-extra-params": "true"\n}' },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.queryByRole('alert')).not.toBeInTheDocument();
  },
};

/** The app's own headers can't be set. */
export const Refused: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.type(canvas.getByLabelText('Extra request headers (JSON)'), '{{"Authorization": "x"}');
    await expect(canvas.getByRole('alert')).toHaveTextContent("Extra request headers can't set Authorization");
  },
};

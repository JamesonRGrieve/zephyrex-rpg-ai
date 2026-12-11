// SPDX-License-Identifier: AGPL-3.0-or-later
import type { Meta, StoryObj } from '@storybook/nextjs';
import { expect, fn, userEvent, within } from 'storybook/test';
import { StoryFlag } from './StoryFlag';

const meta: Meta<typeof StoryFlag> = {
  title: 'Play/Story flag',
  component: StoryFlag,
  args: { onRewrite: fn(), onFork: fn(), onDismiss: fn(), onCarry: fn() },
};
export default meta;
type Story = StoryObj<typeof StoryFlag>;

/** A flagged line: nothing is rewritten until the person picks (the operator's Missing Merchant, 2026-12-08). */
export const Flagged: Story = {
  args: {
    flag: { note: 'Delphine Halloway uses something she doesn’t carry (she carries: Orrin’s Glove).' },
  },
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole('status')).toHaveTextContent('Story check:');
    await userEvent.click(canvas.getByRole('button', { name: 'Rewrite' }));
    await expect(args.onRewrite).toHaveBeenCalledOnce();
    await userEvent.click(canvas.getByRole('button', { name: 'Fork' }));
    await expect(args.onFork).toHaveBeenCalledOnce();
    await userEvent.click(canvas.getByRole('button', { name: 'Dismiss' }));
    await expect(args.onDismiss).toHaveBeenCalledOnce();
  },
};

/**
 * Someone brings out a thing the game doesn't have them carry, named: the line may be right and the records short, so
 * Add to inventory is offered beside Rewrite and Fork (the operator, 2026-12-11; Inspector Mira Kettle's notebook).
 */
export const NotCarried: Story = {
  args: {
    flag: {
      note: 'Inspector Mira Kettle uses Book, which they don’t carry (they carry: Dagger, Shortbow, Thieves’ Tools).',
      item: { id: 'book', name: 'Book' },
    },
  },
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole('status')).toHaveTextContent('uses Book');
    await userEvent.click(canvas.getByRole('button', { name: 'Add Book to inventory' }));
    await expect(args.onCarry).toHaveBeenCalledOnce();
    await expect(canvas.getByRole('button', { name: 'Rewrite' })).toBeEnabled();
  },
};

/** No item named (another check, or nothing in the campaign matches): nothing to add, so no Add to inventory. */
export const NothingToAdd: Story = {
  args: { flag: { note: 'Inspector Mira Kettle uses something they don’t carry (they carry: Dagger).' } },
  play: async ({ canvasElement }) => {
    await expect(within(canvasElement).queryByRole('button', { name: /to inventory/ })).toBeNull();
  },
};

/** While a telling is written, the choices wait. */
export const Busy: Story = {
  args: { flag: { note: 'The line breaks the story’s tone.' }, busy: true },
  play: async ({ canvasElement }) => {
    await expect(within(canvasElement).getByRole('button', { name: 'Rewrite' })).toBeDisabled();
  },
};

/** No flag: nothing is shown. */
export const None: Story = {
  args: { flag: undefined },
  play: async ({ canvasElement }) => {
    await expect(within(canvasElement).queryByRole('status')).toBeNull();
  },
};

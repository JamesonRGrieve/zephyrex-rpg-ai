// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * A story check's flag on an AI line (the operator, 2026-12-08, qq #104: "Flag with an option to fork or rewrite"): what
 * the line gets wrong about the game, and the person's choice. Nothing is written again on its own: Rewrite tells the
 * line again in place (a further version of the same line), Fork tells it again beside it (a branch), Dismiss keeps it.
 * Where the line was right and the records short (the inventory check: someone brings out a thing the game doesn't have
 * them carry, named as one of the campaign's items), Add to inventory makes it theirs instead (the operator, 2026-12-11).
 * Table information only: it never enters the story.
 */
import { Flag, PackagePlus } from 'lucide-react';
import type { ReactElement } from 'react';
import { Button } from 'zephyrex/ui/button';

export interface StoryFlagValue {
  /** What the line gets wrong, in words (storyNote). */
  note: string;
  /** The thing the inventory check found they don't carry, named (the operator, 2026-12-11): Add to inventory gives it. */
  item?: { id: string; name: string };
}

export function StoryFlag({
  flag,
  busy = false,
  onRewrite,
  onFork,
  onDismiss,
  onCarry,
}: {
  flag: StoryFlagValue | undefined;
  /** A telling is being written: the choices wait. */
  busy?: boolean;
  onRewrite: () => void;
  onFork: () => void;
  onDismiss: () => void;
  /** The thing the line brings out becomes the speaker's; offered only for the inventory check. */
  onCarry?: () => void;
}): ReactElement | null {
  if (flag === undefined || flag.note.trim() === '') return null;
  return (
    <div role='status' className='mt-2 grid gap-2 rounded-md border border-amber-500/50 bg-amber-500/10 p-3 text-sm'>
      <p className='flex items-start gap-2'>
        <Flag aria-hidden className='mt-0.5 size-4 shrink-0 text-amber-500' />
        <span>
          <span className='font-medium'>Story check: </span>
          {flag.note}
        </span>
      </p>
      <div className='flex flex-wrap gap-2'>
        <Button type='button' size='sm' variant='outline' disabled={busy} onClick={onRewrite}>
          Rewrite
        </Button>
        <Button type='button' size='sm' variant='outline' disabled={busy} onClick={onFork}>
          Fork
        </Button>
        {onCarry !== undefined && flag.item !== undefined && (
          <Button type='button' size='sm' variant='outline' disabled={busy} onClick={onCarry}>
            <PackagePlus aria-hidden className='size-4' />
            Add {flag.item.name} to inventory
          </Button>
        )}
        <Button type='button' size='sm' variant='ghost' disabled={busy} onClick={onDismiss}>
          Dismiss
        </Button>
      </div>
    </div>
  );
}

// SPDX-License-Identifier: AGPL-3.0-or-later
'use client';
import { Eraser } from 'lucide-react';
import { type ReactElement, useSyncExternalStore } from 'react';
import { Button } from 'zephyrex/ui/button';
import { clock, requestTimeline, type TimelineEntry } from '~/features/debug/requestTimeline';
import { cn } from '~/lib/utils';

const NONE: readonly TimelineEntry[] = [];

const startOf = (one: TimelineEntry) => (one.kind === 'request' ? one.dispatchedAt : one.startedAt);

/** "+123 ms" after a start, or "…" while it hasn't happened. */
const after = (start: number, at: number | null) => (at === null ? '…' : `+${at - start} ms`);

/**
 * Every request and round step with millisecond timestamps, in the order they started (the operator, 2026-11-26: "We
 * need ms timestamps for everything for debugging so we can see exactly how long each request takes. Dispatch and
 * response, and how things are being ordered"). Each bar sits where it ran within the whole list's span.
 */
export function RequestTimeline({ entries }: { entries?: readonly TimelineEntry[] }): ReactElement {
  const live = useSyncExternalStore(requestTimeline.subscribe, requestTimeline.snapshot, () => NONE);
  const shown = [...(entries ?? live)].sort((a, b) => startOf(a) - startOf(b) || a.id - b.id);
  if (shown.length === 0) return <p className='text-sm text-muted-foreground'>No requests yet.</p>;
  const first = startOf(shown[0] as TimelineEntry);
  const last = Math.max(...shown.map((one) => one.endedAt ?? startOf(one)), first + 1);
  const span = last - first;
  return (
    <div className='grid gap-2'>
      <div className='flex items-center justify-between gap-2'>
        <p className='text-xs text-muted-foreground'>
          {shown.length} entries, {clock(first)} to {clock(last)} ({span} ms)
        </p>
        {entries === undefined && (
          <Button variant='ghost' size='sm' onClick={() => requestTimeline.clear()}>
            <Eraser aria-hidden className='size-3.5' />
            Clear
          </Button>
        )}
      </div>
      <ol aria-label='Request timeline' className='grid gap-1 font-mono text-xs'>
        {shown.map((one) => {
          const start = startOf(one);
          const end = one.endedAt ?? last;
          const failed = one.kind === 'request' && (one.error !== null || (one.status !== null && one.status >= 400));
          return (
            <li key={one.id} className='grid gap-0.5 rounded-sm border px-2 py-1'>
              <div className='flex flex-wrap items-baseline gap-x-2'>
                <time className='tabular-nums'>{clock(start)}</time>
                {one.kind === 'step' ? (
                  <span className='font-sans font-medium'>{one.label}</span>
                ) : (
                  <span className='break-all'>
                    {one.method} {one.path}
                  </span>
                )}
                {one.kind === 'request' && (
                  <span className={cn('tabular-nums text-muted-foreground', failed && 'text-destructive')}>
                    {one.error ?? (one.status === null ? 'waiting' : one.status)} · headers {after(start, one.headersAt)}
                  </span>
                )}
                <span className='tabular-nums text-muted-foreground'>· done {after(start, one.endedAt)}</span>
              </div>
              <div aria-hidden className='relative h-1 rounded-full bg-muted'>
                <div
                  className={cn(
                    'absolute h-1 rounded-full',
                    one.kind === 'step' ? 'bg-primary/60' : failed ? 'bg-destructive' : 'bg-primary',
                  )}
                  style={{
                    left: `${((start - first) / span) * 100}%`,
                    width: `${Math.max(((end - start) / span) * 100, 0.5)}%`,
                  }}
                />
              </div>
            </li>
          );
        })}
      </ol>
    </div>
  );
}

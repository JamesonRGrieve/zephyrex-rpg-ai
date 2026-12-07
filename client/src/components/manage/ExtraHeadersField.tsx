// SPDX-License-Identifier: AGPL-3.0-or-later
'use client';
/**
 * An endpoint's extra request headers (SillyTavern's custom headers), typed as JSON: sent with every request to
 * it, never over the app's own. E.g. `{"x-bf-passthrough-extra-params": "true"}` for a gateway that drops extra
 * request fields otherwise (Self Hosted AI, 2026-12-07). Says at once why what's typed can't be kept.
 */
import { type ReactElement, useId } from 'react';
import { Label } from 'zephyrex/ui/label';
import { Textarea } from 'zephyrex/ui/textarea';
import { readExtraHeaders } from '~/features/models/extraHeaders';

/** The text the field starts with for stored headers: blank for none, else pretty JSON. */
export const extraHeadersText = (value: Readonly<Record<string, string>> | undefined): string =>
  value === undefined || Object.keys(value).length === 0 ? '' : JSON.stringify(value, null, 2);

export function ExtraHeadersField({
  text,
  onChange,
}: {
  text: string;
  onChange: (text: string) => void;
}): ReactElement {
  const id = useId();
  const read = readExtraHeaders(text);
  const problem = 'problem' in read ? read.problem : null;
  return (
    <div className='grid gap-1.5'>
      <Label htmlFor={id}>Extra request headers (JSON)</Label>
      <p id={`${id}-hint`} className='text-xs text-muted-foreground'>
        Sent with every request to this model, for a gateway that needs them. For example{' '}
        <code>{'{"x-bf-passthrough-extra-params": "true"}'}</code> lets a gateway pass extra request fields on.
      </p>
      <Textarea
        id={id}
        rows={2}
        value={text}
        spellCheck={false}
        className='font-mono text-sm'
        placeholder='{"x-bf-passthrough-extra-params": "true"}'
        aria-invalid={problem !== null}
        aria-describedby={`${id}-hint${problem === null ? '' : ` ${id}-problem`}`}
        onChange={(event) => onChange(event.target.value)}
      />
      {problem !== null && (
        <p id={`${id}-problem`} role='alert' className='text-sm text-destructive'>
          {problem}
        </p>
      )}
    </div>
  );
}

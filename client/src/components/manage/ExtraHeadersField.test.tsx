// SPDX-License-Identifier: AGPL-3.0-or-later
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useState } from 'react';
import { describe, expect, it } from 'vitest';
import { ExtraHeadersField, extraHeadersText } from './ExtraHeadersField';

function Harness({ start = '' }: { start?: string }) {
  const [text, setText] = useState(start);
  return <ExtraHeadersField text={text} onChange={setText} />;
}

describe('ExtraHeadersField', () => {
  it('says why typed headers cannot be kept, and clears once they can', async () => {
    render(<Harness />);
    const box = screen.getByLabelText('Extra request headers (JSON)');
    await userEvent.type(box, '{{"Host": "x"}');
    expect(screen.getByRole('alert')).toHaveTextContent("Extra request headers can't set Host");
    expect(box).toHaveAttribute('aria-invalid', 'true');
    await userEvent.clear(box);
    await userEvent.type(box, '{{"x-bf-passthrough-extra-params": "true"}');
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  });

  it('starts blank for none and as pretty JSON for stored headers', () => {
    expect(extraHeadersText({})).toBe('');
    expect(extraHeadersText(undefined)).toBe('');
    expect(extraHeadersText({ 'x-a': '1' })).toBe('{\n  "x-a": "1"\n}');
  });
});

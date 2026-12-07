// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * Extra request headers per endpoint (SillyTavern's custom headers): sent with every request to that endpoint,
 * never over the app's own (the contract's `extra_body.reserved_headers`). Self Hosted AI, 2026-12-07: bifrost
 * passes extra fields such as `stop_token_ids` on only when the request says `x-bf-passthrough-extra-params: true`.
 * Pure; the twin of the SaaS server's ExtraBody.py (extra_headers_problem, with_extra_headers).
 */
import { EXTRA_BODY } from '~/contract';

export type ExtraHeaders = Readonly<Record<string, string>>;

const RESERVED = new Set((EXTRA_BODY.reserved_headers as readonly string[]).map((name) => name.toLowerCase()));

const isObject = (value: unknown): value is Record<string, unknown> =>
  typeof value === 'object' && value !== null && !Array.isArray(value);

/** Why `value` can't be kept as an endpoint's extra request headers, or null. */
export function extraHeadersProblem(value: unknown): string | null {
  if (!isObject(value)) return 'Extra request headers are a JSON object';
  const names = Object.keys(value);
  if (names.length > EXTRA_BODY.max_keys) return `Extra request headers hold at most ${EXTRA_BODY.max_keys} headers`;
  const reserved = names.filter((name) => RESERVED.has(name.toLowerCase()));
  if (reserved.length > 0) return `Extra request headers can't set ${reserved.join(', ')}`;
  if (names.some((name) => name.trim() === '' || typeof value[name] !== 'string'))
    return 'Each extra request header is a name and a text value';
  if (new TextEncoder().encode(JSON.stringify(value)).length > EXTRA_BODY.max_bytes)
    return `Extra request headers are at most ${EXTRA_BODY.max_bytes} bytes`;
  return null;
}

/** The request's headers with the endpoint's own added, never over the app's. */
export function withExtraHeaders(
  headers: Readonly<Record<string, string>>,
  extra: ExtraHeaders | null | undefined,
): Record<string, string> {
  const merged: Record<string, string> = {};
  for (const [name, value] of Object.entries(extra ?? {})) {
    if (!RESERVED.has(name.toLowerCase())) merged[name] = String(value);
  }
  return { ...merged, ...headers };
}

/** The text a person typed in the endpoint form, read as extra headers: the object, or why not. */
export function readExtraHeaders(text: string): { value: Record<string, string> } | { problem: string } {
  if (text.trim() === '') return { value: {} };
  let parsed: unknown;
  try {
    parsed = JSON.parse(text);
  } catch {
    return { problem: 'Extra request headers must be valid JSON' };
  }
  const problem = extraHeadersProblem(parsed);
  return problem === null ? { value: parsed as Record<string, string> } : { problem };
}

/** An endpoint's stored extra headers (a JSON column) as an object; none when unreadable. */
export function storedExtraHeaders(stored: string | null | undefined): ExtraHeaders {
  if (stored === null || stored === undefined || stored === '') return {};
  try {
    const value: unknown = JSON.parse(stored);
    return isObject(value) && extraHeadersProblem(value) === null ? (value as ExtraHeaders) : {};
  } catch {
    return {};
  }
}

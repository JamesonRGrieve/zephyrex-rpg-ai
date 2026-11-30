// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * A chat's decision calls, read newest first and only as far back as anything new or still running (the
 * operator, 2026-11-30: "This chat could not be loaded. NetworkError"). Every open chat read all of them,
 * thousands of rows, every 2 s while a turn ran, and that held the whole server up. A finished call never
 * changes, so once a page holds only finished calls already known, and nothing older is still running, the
 * rest is already known.
 */

type Get = (path: string, query: Record<string, string>) => Promise<unknown>;

const field = (row: unknown, key: string): string => {
  const value: unknown = Reflect.get(Object(row), key);
  return typeof value === 'string' ? value : '';
};

/**
 * `known` (id → row) brought up to date from `path`, read newest first in pages of `page`; the rows oldest
 * first.
 */
export async function newestRows(
  get: Get,
  path: string,
  key: string,
  chatId: string,
  known: Map<string, unknown>,
  page = 200,
): Promise<unknown[]> {
  const running = [...known.values()].filter((row) => field(row, 'status') === 'running');
  const oldestRunning = running.reduce<string | null>(
    (oldest, row) => (oldest === null || field(row, 'created_at') < oldest ? field(row, 'created_at') : oldest),
    null,
  );
  for (let offset = 0; ; offset += page) {
    const answer = await get(path, {
      chat_id: chatId,
      sort_by: 'created_at',
      sort_order: 'desc',
      limit: String(page),
      offset: String(offset),
    });
    const rows: unknown = Reflect.get(Object(answer), key);
    const got: unknown[] = Array.isArray(rows) ? rows : [];
    const settled = got.every((row) => {
      const before = known.get(field(row, 'id'));
      return before !== undefined && field(before, 'status') !== 'running';
    });
    for (const row of got) if (field(row, 'id') !== '') known.set(field(row, 'id'), row);
    const last = got.length > 0 ? field(got[got.length - 1], 'created_at') : '';
    if (got.length < page || (settled && (oldestRunning === null || last < oldestRunning))) break;
  }
  return [...known.values()].sort((a, b) => field(a, 'created_at').localeCompare(field(b, 'created_at')));
}

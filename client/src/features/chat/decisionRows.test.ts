// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it, vi } from 'vitest';
import { newestRows } from './decisionRows';

const row = (id: string, at: string, status = 'done') => ({ id, created_at: at, status });

/** A server holding `rows`, answering newest first in the asked page. */
function server(rows: ReturnType<typeof row>[]) {
  return vi.fn(async (_path: string, query: Record<string, string>) => {
    const sorted = [...rows].sort((a, b) => b.created_at.localeCompare(a.created_at));
    const from = Number(query.offset);
    return { decision_calls: sorted.slice(from, from + Number(query.limit)) };
  });
}

describe('newestRows', () => {
  it('reads every page the first time, oldest first', async () => {
    const rows = ['01', '02', '03', '04', '05'].map((at) => row(`c${at}`, at));
    const get = server(rows);
    const got = await newestRows(get, '/v1/decision_call', 'decision_calls', 'chat', new Map(), 2);
    expect(got.map((one) => Reflect.get(Object(one), 'id'))).toEqual(['c01', 'c02', 'c03', 'c04', 'c05']);
    expect(get).toHaveBeenCalledTimes(3);
    expect(get.mock.calls[0][1]).toMatchObject({ chat_id: 'chat', sort_by: 'created_at', sort_order: 'desc' });
  });

  it('stops at the first page of finished calls it already knows', async () => {
    const rows = ['01', '02', '03', '04', '05', '06'].map((at) => row(`c${at}`, at));
    const known = new Map<string, unknown>();
    await newestRows(server(rows), '/p', 'decision_calls', 'chat', known, 2);
    const get = server([...rows, row('c07', '07')]);
    const got = await newestRows(get, '/p', 'decision_calls', 'chat', known, 2);
    expect(got).toHaveLength(7);
    expect(get).toHaveBeenCalledTimes(2);
  });

  it('reads back as far as the oldest call still running', async () => {
    const rows = ['01', '02', '03', '04', '05', '06'].map((at) => row(`c${at}`, at, at === '02' ? 'running' : 'done'));
    const known = new Map<string, unknown>();
    await newestRows(server(rows), '/p', 'decision_calls', 'chat', known, 2);
    const finished = rows.map((one) => (one.id === 'c02' ? { ...one, status: 'done' } : one));
    const get = server(finished);
    const got = await newestRows(get, '/p', 'decision_calls', 'chat', known, 2);
    expect(get).toHaveBeenCalledTimes(4);
    expect(got.find((one) => Reflect.get(Object(one), 'id') === 'c02')).toMatchObject({ status: 'done' });
  });
});

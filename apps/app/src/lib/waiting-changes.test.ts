import { describe, expect, it } from 'vitest';

import { withWaitingChanges, type TaskLike } from './waiting-changes';

const task = (id: string, status: TaskLike['status'] = 'open'): TaskLike => ({
  id,
  title: `Task ${id}`,
  status,
  created_at: '2026-11-19T10:00:00Z',
  updated_at: '2026-11-19T10:00:00Z',
});

describe('waiting changes over the server list', () => {
  it('shows a task added offline before the server has it, newest first', () => {
    const { tasks, waiting } = withWaitingChanges(
      [task('a')],
      [{ kind: 'add', id: 'b', title: 'New', createdAt: '2026-11-19T11:00:00Z' }],
    );

    expect(tasks?.map((shown) => shown.id)).toEqual(['b', 'a']);
    expect([...waiting]).toEqual(['b']);
  });

  it('keeps a queued task even when a refetch returned a list without it', () => {
    // Two adds waiting; the server has neither yet (the refetch ran first).
    const { tasks } = withWaitingChanges(
      [task('a')],
      [
        { kind: 'add', id: 'b', title: 'First', createdAt: '2026-11-19T11:00:00Z' },
        { kind: 'add', id: 'c', title: 'Second', createdAt: '2026-11-19T11:01:00Z' },
      ],
    );

    expect(tasks?.map((shown) => shown.id)).toEqual(['c', 'b', 'a']);
  });

  it("doesn't show a task twice once the server has it", () => {
    const { tasks } = withWaitingChanges(
      [task('b'), task('a')],
      [{ kind: 'add', id: 'b', title: 'New', createdAt: '2026-11-19T11:00:00Z' }],
    );

    expect(tasks?.map((shown) => shown.id)).toEqual(['b', 'a']);
  });

  it('applies changes in order, so one added and completed offline shows done', () => {
    const { tasks } = withWaitingChanges(
      [],
      [
        { kind: 'add', id: 'b', title: 'New', createdAt: '2026-11-19T11:00:00Z' },
        { kind: 'set-status', id: 'b', status: 'done' },
      ],
    );

    expect(tasks?.map((shown) => [shown.id, shown.status])).toEqual([['b', 'done']]);
  });

  it('waits for the list before changing statuses', () => {
    const { tasks, waiting } = withWaitingChanges(undefined, [{ kind: 'set-status', id: 'a', status: 'done' }]);

    expect(tasks).toBeUndefined();
    expect([...waiting]).toEqual(['a']);
  });
});

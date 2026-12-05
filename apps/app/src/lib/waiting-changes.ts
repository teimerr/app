/**
 * Task changes still on their way, drawn over the server's list. Pure, so it
 * runs in unit tests; `useTaskList` feeds it the mutation queue.
 */
export type TaskLike = {
  id: string;
  title: string;
  status: 'open' | 'done';
  created_at: string;
  updated_at: string;
};

export type WaitingChange =
  | { kind: 'add'; id: string; title: string; createdAt: string }
  | { kind: 'set-status'; id: string; status: TaskLike['status'] };

/**
 * The tasks as the person should see them: each waiting change shown as if
 * the server had already taken it. A change the server refuses leaves the
 * queue, so the task falls back to what the server holds.
 */
export function withWaitingChanges<T extends TaskLike>(
  tasks: readonly T[] | undefined,
  changes: readonly WaitingChange[],
): (T | TaskLike)[] | undefined {
  let shown: (T | TaskLike)[] | undefined = tasks === undefined ? undefined : [...tasks];
  for (const change of changes) {
    if (change.kind === 'add') {
      const list = shown ?? [];
      if (!list.some((task) => task.id === change.id)) {
        shown = [
          {
            id: change.id,
            title: change.title,
            status: 'open',
            created_at: change.createdAt,
            updated_at: change.createdAt,
          },
          ...list,
        ];
      }
    } else {
      shown = shown?.map((task) => (task.id === change.id ? { ...task, status: change.status } : task));
    }
  }
  return shown;
}

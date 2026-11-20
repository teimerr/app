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

/** The tasks as the person should see them, and the IDs of those with a change waiting. */
export function withWaitingChanges<T extends TaskLike>(
  tasks: readonly T[] | undefined,
  changes: readonly WaitingChange[],
): { tasks: (T | TaskLike)[] | undefined; waiting: Set<string> } {
  let shown: (T | TaskLike)[] | undefined = tasks === undefined ? undefined : [...tasks];
  const waiting = new Set<string>();
  for (const change of changes) {
    waiting.add(change.id);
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
  return { tasks: shown, waiting };
}

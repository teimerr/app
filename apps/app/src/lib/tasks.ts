import {
  useMutation,
  useMutationState,
  useQuery,
  type Mutation,
  type QueryClient,
} from '@tanstack/react-query';
import { randomUUID } from 'expo-crypto';

import { unwrap, type ApiClient, type Task } from './api';
import { KEYS } from './keys';
import { withWaitingChanges, type WaitingChange } from './waiting-changes';

/**
 * Tasks: listed from the server, added and completed with the change shown
 * at once, as if it had already been saved. Nothing marks a change still on
 * its way; one the server refuses is undone and the list says it wasn't saved.
 *
 * The cache holds only what the server said. Changes still on their way are
 * drawn over it from the mutation queue (`useTaskList`), so a refetch can't
 * hide one: not a live update from another device, not the refetch when the
 * device comes back online. A change made offline waits in the queue (a
 * paused mutation), is kept with the cache across restarts, and is sent when
 * the server can be reached. Changes go out one after another (one scope), so
 * a task added and completed offline is added first. Adding uses an ID the app
 * chose, so a retry after a lost answer can't add the task twice.
 */
const TASKS = KEYS.tasks;
const ADD = [...TASKS, 'add'] as const;
const SET_STATUS = [...TASKS, 'set-status'] as const;
const SCOPE = { id: 'tasks' };

type AddTask = { id: string; title: string; createdAt: string };
type SetStatus = { id: string; status: Task['status'] };

/**
 * How task changes run. Registered when a session starts, before paused
 * changes from an earlier run resume: those know only their key and variables.
 */
export function registerTaskMutations(queryClient: QueryClient, api: ApiClient): void {
  // The server's answer goes into the cache at once, so the task doesn't
  // blink out between the change leaving the queue and the refetch.
  const keep = async (task: Task) => {
    await queryClient.cancelQueries({ queryKey: TASKS });
    queryClient.setQueryData<Task[]>(TASKS, (tasks = []) =>
      tasks.some((known) => known.id === task.id)
        ? tasks.map((known) => (known.id === task.id ? task : known))
        : [task, ...tasks],
    );
  };
  // A change leaves the queue without waiting for this refetch. If the
  // network drops, the refetch waits for it to come back, and TanStack resumes
  // paused changes before paused queries: the changes queued behind this one
  // would never be sent.
  const refetch = () => {
    void queryClient.invalidateQueries({ queryKey: TASKS });
  };

  queryClient.setMutationDefaults(ADD, {
    scope: SCOPE,
    mutationFn: (task: AddTask) =>
      unwrap(api.POST('/api/v1/tasks', { body: { id: task.id, title: task.title } })),
    onSuccess: keep,
    onSettled: refetch,
  });
  queryClient.setMutationDefaults(SET_STATUS, {
    scope: SCOPE,
    mutationFn: (change: SetStatus) =>
      unwrap(
        api.PATCH('/api/v1/tasks/{task_id}', {
          params: { path: { task_id: change.id } },
          body: { status: change.status },
        }),
      ),
    onSuccess: keep,
    onSettled: refetch,
  });
}

function waitingChange(mutation: Mutation<unknown, Error, unknown>): WaitingChange | null {
  const [, kind] = mutation.options.mutationKey ?? [];
  if (kind === 'add') return { kind, ...(mutation.state.variables as AddTask) };
  if (kind === 'set-status') return { kind, ...(mutation.state.variables as SetStatus) };
  return null;
}

/**
 * The task list as the person should see it: the server's, with the changes
 * still waiting applied in order.
 */
export function useTaskList(api: ApiClient) {
  const query = useQuery({ queryKey: TASKS, queryFn: () => unwrap(api.GET('/api/v1/tasks')) });
  const changes = useMutationState({
    filters: { mutationKey: TASKS, status: 'pending' },
    select: waitingChange,
  });
  const tasks = withWaitingChanges(
    query.data,
    changes.filter((change) => change !== null),
  );
  return { tasks, error: query.error };
}

export function useAddTask() {
  const { mutate } = useMutation<Task, Error, AddTask>({ mutationKey: ADD });
  return (title: string) =>
    mutate({ id: randomUUID(), title, createdAt: new Date().toISOString() });
}

export function useSetTaskStatus() {
  const { mutate } = useMutation<Task, Error, SetStatus>({ mutationKey: SET_STATUS });
  return mutate;
}

/** The latest task change the server refused, to say it wasn't saved. */
export function useFailedTaskChange(): Error | null {
  const failed = useMutationState({
    filters: { mutationKey: TASKS, status: 'error' },
    select: (mutation) => mutation.state.error,
  });
  return failed.at(-1) ?? null;
}

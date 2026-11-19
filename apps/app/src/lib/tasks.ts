import { useMutation, useMutationState, useQuery, type QueryClient } from '@tanstack/react-query';
import { randomUUID } from 'expo-crypto';

import { unwrap, type ApiClient, type Task } from './api';
import { KEYS } from './keys';

const TASKS = KEYS.tasks;

/**
 * Tasks: listed from the server, added and completed with the change shown at
 * once. A change made offline waits in the queue (a paused mutation), is kept
 * with the cache across restarts, and is sent when the device is back online.
 * Changes go out one after another (one scope), so a task added and completed
 * offline is added first. Adding uses an ID the app chose, so a retry after a
 * lost answer can't add the task twice.
 */
const ADD = ['tasks', 'add'] as const;
const SET_STATUS = ['tasks', 'set-status'] as const;
const SCOPE = { id: 'tasks' };

type AddTask = { id: string; title: string; createdAt: string };
type SetStatus = { id: string; status: Task['status'] };

/**
 * How task changes run. Registered when a session starts, before paused
 * changes from an earlier run resume: those know only their key and variables.
 */
export function registerTaskMutations(queryClient: QueryClient, api: ApiClient): void {
  const update = async (change: (tasks: Task[]) => Task[]) => {
    await queryClient.cancelQueries({ queryKey: TASKS });
    queryClient.setQueryData<Task[]>(TASKS, (tasks) => change(tasks ?? []));
  };
  const refetch = () => queryClient.invalidateQueries({ queryKey: TASKS });

  queryClient.setMutationDefaults(ADD, {
    scope: SCOPE,
    mutationFn: (task: AddTask) =>
      unwrap(api.POST('/api/v1/tasks', { body: { id: task.id, title: task.title } })),
    onMutate: (task: AddTask) =>
      update((tasks) => [
        {
          id: task.id,
          title: task.title,
          status: 'open',
          created_at: task.createdAt,
          updated_at: task.createdAt,
        },
        ...tasks.filter((existing) => existing.id !== task.id),
      ]),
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
    onMutate: (change: SetStatus) =>
      update((tasks) =>
        tasks.map((task) => (task.id === change.id ? { ...task, status: change.status } : task)),
      ),
    onSettled: refetch,
  });
}

export function useTasks(api: ApiClient) {
  return useQuery({ queryKey: TASKS, queryFn: () => unwrap(api.GET('/api/v1/tasks')) });
}

export function useAddTask() {
  const mutation = useMutation<Task, Error, AddTask>({ mutationKey: ADD });
  return {
    ...mutation,
    add: (title: string) =>
      mutation.mutate({ id: randomUUID(), title, createdAt: new Date().toISOString() }),
  };
}

export function useSetTaskStatus() {
  return useMutation<Task, Error, SetStatus>({ mutationKey: SET_STATUS });
}

/** The IDs of tasks with a change still waiting to reach the server. */
export function useWaitingTaskIds(): Set<string> {
  const waiting = useMutationState({
    filters: { mutationKey: TASKS, status: 'pending' },
    select: (mutation) => (mutation.state.variables as { id: string } | undefined)?.id,
  });
  return new Set(waiting.filter((id): id is string => id !== undefined));
}


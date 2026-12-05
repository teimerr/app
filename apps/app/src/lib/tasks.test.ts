import { MutationObserver, onlineManager, QueryObserver } from '@tanstack/react-query';
import { afterEach, expect, it, vi } from 'vitest';

import type { ApiClient, Task } from './api';
import { KEYS } from './keys';
import { createQueryClient } from './query';
import { registerTaskMutations } from './tasks';

vi.mock('expo-crypto', () => ({ randomUUID: () => 'unused' }));
vi.mock('./storage', () => ({ STORAGE_KEYS: {}, storage: {} }));

afterEach(() => {
  onlineManager.setOnline(true);
});

const task = (id: string, status: Task['status'] = 'open'): Task =>
  ({
    id,
    title: `Task ${id}`,
    status,
    created_at: '2026-12-04T10:00:00Z',
    updated_at: '2026-12-04T10:00:00Z',
  }) as Task;

const answer = <T>(data: T) => Promise.resolve({ data, response: { ok: true } });

it('sends changes made offline once back online, whatever became of the list refresh', async () => {
  // The refresh after the first save is still on its way when the network
  // drops; every other list request answers.
  let lists = 0;
  const api = {
    GET: vi.fn(() => {
      lists += 1;
      return lists === 2 ? new Promise<never>(() => undefined) : answer([task('a')]);
    }),
    POST: vi.fn((_path: string, { body }: { body: { id: string } }) => answer(task(body.id))),
    PATCH: vi.fn((_path: string, { body }: { body: { status: Task['status'] } }) =>
      answer(task('a', body.status)),
    ),
  };
  const queryClient = createQueryClient();
  queryClient.mount();
  registerTaskMutations(queryClient, api as unknown as ApiClient);
  const list = new QueryObserver(queryClient, {
    queryKey: KEYS.tasks,
    queryFn: () => api.GET().then(({ data }) => data),
  });
  const unsubscribe = list.subscribe(() => undefined);
  await vi.waitFor(() => expect(list.getCurrentResult().data).toEqual([task('a')]));
  const change = (kind: 'add' | 'set-status') =>
    new MutationObserver<unknown, Error, object>(queryClient, { mutationKey: [...KEYS.tasks, kind] });

  void change('add').mutate({ id: 'a', title: 'Task a', createdAt: '2026-12-04T10:00:00Z' });
  await vi.waitFor(() => expect(lists).toBe(2));
  onlineManager.setOnline(false);
  // The event stream reports the save: the refresh on its way is replaced by
  // one that waits for the network.
  void queryClient.invalidateQueries({ queryKey: KEYS.tasks });
  void change('set-status').mutate({ id: 'a', status: 'done' });
  void change('add').mutate({ id: 'b', title: 'Task b', createdAt: '2026-12-04T10:01:00Z' });
  onlineManager.setOnline(true);

  await vi.waitFor(() => {
    expect(api.PATCH).toHaveBeenCalledOnce();
    expect(api.POST).toHaveBeenCalledTimes(2);
  });
  unsubscribe();
  queryClient.unmount();
});

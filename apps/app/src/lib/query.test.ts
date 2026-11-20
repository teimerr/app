import { expect, it, vi } from 'vitest';

import { createQueryClient, openSessionCache, removeSessionCache } from './query';

vi.mock('./storage', () => {
  const saved = new Map<string, string>();
  return {
    STORAGE_KEYS: { queryCache: 'query-cache' },
    storage: {
      getString: (key: string) => saved.get(key),
      set: (key: string, value: string) => saved.set(key, value),
      remove: (key: string) => saved.delete(key),
    },
  };
});

it('restores only the current session’s cache and drops late writes after closing', () => {
  const first = createQueryClient();
  const closeFirst = openSessionCache(first, 'first', () => true);
  first.setQueryData(['tasks'], ['first task']);

  const second = createQueryClient();
  const closeSecond = openSessionCache(second, 'second', () => true);
  expect(second.getQueryData(['tasks'])).toBeUndefined();
  second.setQueryData(['tasks'], ['second task']);

  closeFirst();
  removeSessionCache('first');
  first.setQueryData(['tasks'], ['late result']);
  expect(second.getQueryData(['tasks'])).toEqual(['second task']);
  closeSecond();

  const restored = createQueryClient();
  const closeRestored = openSessionCache(restored, 'second', () => true);
  expect(restored.getQueryData(['tasks'])).toEqual(['second task']);
  closeRestored();

  const old = createQueryClient();
  const closeOld = openSessionCache(old, 'first', () => true);
  expect(old.getQueryData(['tasks'])).toBeUndefined();
  closeOld();
});

import { createAsyncStoragePersister } from '@tanstack/query-async-storage-persister';
import { QueryClient } from '@tanstack/react-query';

import { ApiProblemError, OfflineError, SignedOutError } from './errors';
import { STORAGE_KEYS, storage } from './storage';

const WEEK_MS = 7 * 24 * 60 * 60 * 1000;

/**
 * The app's cache of what the server said, kept on the device (MMKV, or
 * localStorage on the web), so screens show at once and while offline.
 * Changes made offline wait as paused mutations, are kept with the cache,
 * and are sent when the device is back online (`registerTaskMutations`).
 * Signing out clears it all.
 */
export const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      gcTime: WEEK_MS,
      staleTime: 30_000,
      retry: (failures, error) => failures < 3 && isWorthRetrying(error),
    },
    mutations: {
      retry: (failures, error) => failures < 3 && error instanceof OfflineError,
    },
  },
});

function isWorthRetrying(error: unknown): boolean {
  if (error instanceof SignedOutError) return false;
  if (error instanceof ApiProblemError) return error.status >= 500;
  return true;
}

export const persister = createAsyncStoragePersister({
  key: STORAGE_KEYS.queryCache,
  storage: {
    getItem: (key) => storage.getString(key) ?? null,
    setItem: (key, value) => storage.set(key, value),
    removeItem: (key) => {
      storage.remove(key);
    },
  },
});

export const PERSIST_MAX_AGE_MS = WEEK_MS;

/** Forget everything of the account that was signed in. */
export async function clearCache(): Promise<void> {
  await queryClient.cancelQueries();
  queryClient.getMutationCache().clear();
  queryClient.clear();
  await persister.removeClient();
}

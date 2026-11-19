import { QueryClient, type Mutation } from '@tanstack/react-query';
import type { PersistedClient, Persister } from '@tanstack/react-query-persist-client';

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
      // Out of reach counts as offline (`serverUnreachable`): the change
      // pauses until the server answers, however long that takes. Any other
      // error fails it.
      retry: (_failures, error) => error instanceof OfflineError,
    },
  },
});

function isWorthRetrying(error: unknown): boolean {
  if (error instanceof SignedOutError) return false;
  if (error instanceof ApiProblemError) return error.status >= 500;
  return true;
}

/**
 * Kept on the device at every change, written at once: MMKV and localStorage
 * are synchronous, so a change is saved within the tap that made it, before
 * the app can be closed or the tab reloaded. Every change still on its way is
 * kept, marked paused, so it resumes when the app opens again, whether it was
 * waiting for the network, for the change before it, or already sent: the
 * task requests are safe to repeat (a create carries its own ID).
 *
 * This writes the whole cache on each change, which is cheap at Phase 0's
 * size; a larger cache would write queries less often than changes.
 */
export const persister: Persister = {
  persistClient: (client) => {
    storage.set(STORAGE_KEYS.queryCache, JSON.stringify(resumable(client)));
  },
  restoreClient: () => {
    const saved = storage.getString(STORAGE_KEYS.queryCache);
    try {
      return saved === undefined ? undefined : (JSON.parse(saved) as PersistedClient);
    } catch {
      return undefined;
    }
  },
  removeClient: () => {
    storage.remove(STORAGE_KEYS.queryCache);
  },
};

export const PERSIST_MAX_AGE_MS = WEEK_MS;

/** Which changes to keep: all still on their way (see `persister`). */
export function shouldKeepMutation(mutation: Mutation): boolean {
  return mutation.state.status === 'pending';
}

function resumable(client: PersistedClient): PersistedClient {
  return {
    ...client,
    clientState: {
      ...client.clientState,
      mutations: client.clientState.mutations.map((mutation) => ({
        ...mutation,
        state: { ...mutation.state, isPaused: true },
      })),
    },
  };
}

/** Forget everything of the account that was signed in. */
export async function clearCache(): Promise<void> {
  await queryClient.cancelQueries();
  queryClient.getMutationCache().clear();
  queryClient.clear();
  await persister.removeClient();
}

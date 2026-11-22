import { defaultShouldDehydrateQuery, hydrate, QueryClient } from '@tanstack/react-query';
import {
  persistQueryClientSubscribe,
  type PersistedClient,
  type Persister,
} from '@tanstack/react-query-persist-client';

import { ApiProblemError, OfflineError, SignedOutError } from './errors';
import { STORAGE_KEYS, storage } from './storage';

const WEEK_MS = 7 * 24 * 60 * 60 * 1000;

export function createQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: {
        gcTime: WEEK_MS,
        staleTime: 30_000,
        retry: (failures, error) => failures < 3 && isWorthRetrying(error),
      },
      mutations: {
        retry: (_failures, error) => error instanceof OfflineError,
      },
    },
  });
}

function isWorthRetrying(error: unknown): boolean {
  if (error instanceof SignedOutError) return false;
  if (error instanceof ApiProblemError) return error.status >= 500;
  return true;
}

/**
 * Restore and persist only this session's state. Late results from an ended
 * session stay in its own QueryClient, whose cache is no longer subscribed.
 */
export function openSessionCache(
  queryClient: QueryClient,
  id: string,
  isCurrent: () => boolean,
): () => void {
  const key = cacheKey(id);
  const persister = {
    persistClient: (client: PersistedClient) => {
      if (isCurrent()) storage.set(key, JSON.stringify(resumable(client)));
    },
    restoreClient: () => {
      const saved = storage.getString(key);
      return saved === undefined ? undefined : (JSON.parse(saved) as PersistedClient);
    },
    removeClient: () => {
      storage.remove(key);
    },
  } satisfies Persister;

  if (!isCurrent()) return () => undefined;
  try {
    const saved = persister.restoreClient();
    if (saved !== undefined && Date.now() - saved.timestamp < WEEK_MS) {
      hydrate(queryClient, saved.clientState);
    } else {
      persister.removeClient();
    }
  } catch {
    persister.removeClient();
  }

  return persistQueryClientSubscribe({
    queryClient,
    persister,
    dehydrateOptions: {
      shouldDehydrateQuery: (query) =>
        query.meta?.['persist'] !== false && defaultShouldDehydrateQuery(query),
      shouldDehydrateMutation: (mutation) => mutation.state.status === 'pending',
    },
  });
}

export function removeSessionCache(id: string): void {
  storage.remove(cacheKey(id));
}

export function removeLegacyCache(): void {
  storage.remove(STORAGE_KEYS.queryCache);
}

function cacheKey(id: string): string {
  return `${STORAGE_KEYS.queryCache}:${id}`;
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

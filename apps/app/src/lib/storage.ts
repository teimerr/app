import { createMMKV } from 'react-native-mmkv';

/**
 * What the app keeps on the device that isn't a secret: the query cache, so
 * tasks show at once and while offline, and the last self-hosted address.
 * MMKV on phones; on the web, it falls back to localStorage. Tokens live in
 * the platform's secure storage instead (`token-store`).
 */
export const storage = createMMKV({ id: 'teimerr' });

export const STORAGE_KEYS = {
  queryCache: 'query-cache',
  lastSelfHostedServer: 'last-self-hosted-server',
} as const;

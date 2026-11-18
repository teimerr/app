import createClient from 'openapi-fetch';

import type { paths } from './schema';

export type { components, paths } from './schema';

export interface ApiClientOptions {
  /** Server origin, as returned by normalizeServerUrl from @teimerr/core. */
  baseUrl: string;
  /** Defaults to the global fetch. */
  fetch?: typeof globalThis.fetch;
}

export function createApiClient({ baseUrl, fetch }: ApiClientOptions) {
  return createClient<paths>({ baseUrl, fetch });
}

export type ApiClient = ReturnType<typeof createApiClient>;

import createClient from 'openapi-fetch';

import type { components, paths } from './schema';

export type { components, paths } from './schema';

/** Every error response: Problem Details (RFC 9457), sent as application/problem+json. */
export type Problem = components['schemas']['Problem'];
export type ServerInfo = components['schemas']['ServerInfo'];
export type Task = components['schemas']['Task'];

export interface ApiClientOptions {
  /** Server origin, as returned by normalizeServerUrl from @teimerr/core. */
  baseUrl: string;
  /** Defaults to the global fetch. openapi-fetch hands it a Request. */
  fetch?: (request: Request) => Promise<Response>;
}

export function createApiClient({ baseUrl, fetch }: ApiClientOptions) {
  return createClient<paths>({ baseUrl, fetch });
}

export type ApiClient = ReturnType<typeof createApiClient>;

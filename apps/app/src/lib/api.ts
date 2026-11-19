import type { ApiClient, components, Problem } from '@teimerr/api-client';

import { ApiProblemError } from './errors';

export type Task = components['schemas']['Task'];
export type Me = components['schemas']['Me'];
export type DeviceSession = components['schemas']['DeviceSession'];
export type Invite = components['schemas']['Invite'];
export type ServerInfo = components['schemas']['ServerInfo'];
export type { ApiClient };

/** The data of an API response, or an ApiProblemError with the server's detail. */
export async function unwrap<T>(
  call: Promise<{ data?: T; error?: Problem | undefined; response: Response }>,
): Promise<T> {
  const { data, error, response } = await call;
  if (error !== undefined || !response.ok) {
    throw new ApiProblemError(response.status, error?.detail ?? undefined);
  }
  return data as T;
}

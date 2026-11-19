import type { ApiClient } from './api';
import type { PushStatus } from './push';

/** The web app gets no notifications; it can send a test push to the account's phones. */
export type { PushStatus };

export function registerForPush(_api: ApiClient): Promise<PushStatus> {
  return Promise.resolve('unavailable');
}

export const PUSH_SUPPORTED = false;

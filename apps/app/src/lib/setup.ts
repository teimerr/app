import { useEffect, useState } from 'react';
import { createApiClient } from '@teimerr/api-client';

import { unwrap } from './api';
import { tabStorage } from './browser';
import type { components } from '@teimerr/api-client';

export type SetupInfo = components['schemas']['SetupInfo'];

/**
 * The setup screen's progress, kept with the tab (sessionStorage): the test
 * sign-in leaves for the login provider, and on an error /auth sends the
 * person back here, to the step they were on. The client secret is never
 * kept; the server holds it, encrypted, until the test sign-in succeeds.
 */
export type SetupProgress = { code: string; info: SetupInfo; clientId: string };

const KEY = 'teimerr.setup';

export function loadSetupProgress(): SetupProgress | null {
  const raw = tabStorage.get(KEY);
  try {
    return raw === null ? null : (JSON.parse(raw) as SetupProgress);
  } catch {
    return null;
  }
}

export function saveSetupProgress(progress: SetupProgress | null): void {
  if (progress === null) tabStorage.remove(KEY);
  else tabStorage.set(KEY, JSON.stringify(progress));
}

/** The setup API needs no session: the code is the credential. */
export function setupApi(server: string) {
  const api = createApiClient({ baseUrl: server });
  return {
    enterCode: (code: string) => unwrap(api.POST('/api/v1/setup/code', { body: { code } })),
    provideToTest: (body: { code: string; kind: SetupInfo['providers'][number]['kind']; client_id: string; client_secret: string }) =>
      unwrap(api.PUT('/api/v1/setup/provider', { body })),
  };
}

// A code from the address, held for the moment it takes to drop it from there.
let carried: string | null = null;

export function carryCode(code: string): void {
  carried = code;
}

/**
 * The carried code, read while rendering and forgotten once on screen: a
 * render React throws away must not use it up (see `useFlash`).
 */
export function useCarriedCode(): string | null {
  const [code] = useState(() => carried);
  useEffect(() => {
    if (code !== null && carried === code) carried = null;
  }, [code]);
  return code;
}

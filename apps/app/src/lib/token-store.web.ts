import type { StoredSession } from './token-store';

export type { StoredSession };

const KEY = 'teimerr.signed-in';
let inMemory: StoredSession | null = null;
let useMemory = false;

/** The marker contains the server and session ID. The browser holds the refresh cookie. */
function readSession(): StoredSession | null {
  if (useMemory) return inMemory;
  try {
    const raw = localStorage.getItem(KEY);
    if (raw === null) return null;
    const stored = JSON.parse(raw) as Partial<StoredSession> | null;
    if (stored && typeof stored.server === 'string' && typeof stored.id === 'string') {
      return { server: stored.server, id: stored.id };
    }
  } catch {
    // Legacy markers contain only an origin. They cannot identify a session.
  }
  return null;
}

export async function loadSession(): Promise<StoredSession | null> {
  return readSession();
}

export async function saveSession({ server, id }: StoredSession): Promise<void> {
  try {
    localStorage.setItem(KEY, JSON.stringify({ server, id }));
    useMemory = false;
    inMemory = null;
  } catch {
    useMemory = true;
    inMemory = { server, id };
  }
}

export async function clearSession(id: string): Promise<void> {
  if (!matchesSession(id)) return;
  if (useMemory) inMemory = null;
  else localStorage.removeItem(KEY);
}

export function matchesSession(id: string): boolean {
  return readSession()?.id === id;
}

export function watchSession(changed: () => void): () => void {
  const listener = (event: StorageEvent) => {
    if (event.storageArea === localStorage && (event.key === KEY || event.key === null)) changed();
  };
  window.addEventListener('storage', listener);
  return () => window.removeEventListener('storage', listener);
}

/** Read the ID from a token received directly from the same-origin token endpoint. */
export function newSessionId(accessToken: string): string | null {
  const payload = accessToken.split('.')[1];
  if (payload === undefined) return null;
  try {
    const claims = JSON.parse(atob(payload.replaceAll('-', '+').replaceAll('_', '/'))) as {
      sid?: unknown;
    } | null;
    return typeof claims?.sid === 'string' && claims.sid !== '' ? claims.sid : null;
  } catch {
    return null;
  }
}

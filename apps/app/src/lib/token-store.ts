import { randomUUID } from 'expo-crypto';
import * as SecureStore from 'expo-secure-store';

export type StoredSession = {
  id: string;
  server: string;
  /** On phones only. The web app uses an httpOnly cookie. */
  refreshToken?: string;
};

const KEY = 'teimerr.session';

// A refresh already writing to secure storage must finish before sign-out
// deletes the record. An old session must never delete its replacement.
let pending = Promise.resolve();

function change<T>(work: () => Promise<T>): Promise<T> {
  const result = pending.then(work);
  pending = result.then(() => undefined, () => undefined);
  return result;
}

type StoredPhoneSession = { id?: string; server: string; refreshToken: string };

async function readSession(): Promise<StoredPhoneSession | null> {
  const raw = await SecureStore.getItemAsync(KEY);
  if (raw === null) return null;
  try {
    const stored = JSON.parse(raw) as Partial<StoredSession> | null;
    if (stored && typeof stored.server === 'string' && typeof stored.refreshToken === 'string') {
      return {
        ...(typeof stored.id === 'string' ? { id: stored.id } : {}),
        server: stored.server,
        refreshToken: stored.refreshToken,
      };
    }
  } catch {
    // Unreadable: start signed out.
  }
  return null;
}

function writeSession(session: StoredSession): Promise<void> {
  return SecureStore.setItemAsync(KEY, JSON.stringify(session), {
    keychainAccessible: SecureStore.AFTER_FIRST_UNLOCK,
  });
}

export function loadSession(): Promise<StoredSession | null> {
  return change(async () => {
    const stored = await readSession();
    if (stored === null) return null;
    const session = { ...stored, id: stored.id ?? randomUUID() };
    // Keep existing phone logins. A new ID also separates them from legacy caches.
    if (stored.id === undefined) await writeSession(session);
    return session;
  });
}

export function saveSession(session: StoredSession): Promise<void> {
  return change(() => writeSession(session));
}

export function clearSession(id: string): Promise<void> {
  return change(async () => {
    if ((await readSession())?.id === id) await SecureStore.deleteItemAsync(KEY);
  });
}

export function matchesSession(_id: string): boolean {
  return true;
}

export function watchSession(_changed: () => void): () => void {
  return () => undefined;
}

export function newSessionId(_accessToken: string): string | null {
  return randomUUID();
}

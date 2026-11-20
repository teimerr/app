import * as SecureStore from 'expo-secure-store';

/**
 * Where a phone keeps its session between starts: the server and the refresh
 * token, in the Keychain (iOS) or the Keystore (Android). The web app keeps
 * nothing here; its refresh token is an httpOnly cookie (token-store.web.ts).
 */
export type StoredSession = {
  server: string;
  /** On phones only; the web app's is a cookie. */
  refreshToken?: string;
};

const KEY = 'teimerr.session';

export async function loadSession(): Promise<StoredSession | null> {
  const raw = await SecureStore.getItemAsync(KEY);
  if (raw === null) return null;
  try {
    const parsed: unknown = JSON.parse(raw);
    // A phone's session can be resumed only with its refresh token.
    if (
      typeof parsed === 'object' &&
      parsed !== null &&
      typeof (parsed as Record<string, unknown>)['server'] === 'string' &&
      typeof (parsed as Record<string, unknown>)['refreshToken'] === 'string'
    ) {
      return parsed as StoredSession;
    }
  } catch {
    // Unreadable: start signed out.
  }
  return null;
}

export async function saveSession(session: StoredSession): Promise<void> {
  await SecureStore.setItemAsync(KEY, JSON.stringify(session), {
    keychainAccessible: SecureStore.AFTER_FIRST_UNLOCK,
  });
}

export async function clearSession(): Promise<void> {
  await SecureStore.deleteItemAsync(KEY);
}

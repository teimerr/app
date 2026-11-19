import type { StoredSession } from './token-store';

/**
 * The web app stores no tokens: the server keeps its refresh token in an
 * httpOnly cookie that only /oauth/token receives, and the access token lives
 * in memory. What it keeps is a marker that this browser signed in to this
 * server, so a browser that never did isn't sent to /oauth/token on every
 * visit only to be refused.
 */
export type { StoredSession };

const KEY = 'teimerr.signed-in';

export function loadSession(): Promise<StoredSession | null> {
  const server = readMarker();
  return Promise.resolve(server === null ? null : { server });
}

export function saveSession(session: StoredSession): Promise<void> {
  try {
    localStorage.setItem(KEY, session.server);
  } catch {
    // Storage is off: the next visit starts signed out.
  }
  return Promise.resolve();
}

export function clearSession(): Promise<void> {
  try {
    localStorage.removeItem(KEY);
  } catch {
    // Nothing to forget.
  }
  return Promise.resolve();
}

function readMarker(): string | null {
  try {
    return localStorage.getItem(KEY);
  } catch {
    return null;
  }
}

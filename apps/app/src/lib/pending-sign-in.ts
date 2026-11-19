import { tabStorage } from './browser';

/**
 * A web sign-in in progress. The tab leaves for the login provider and comes
 * back to /auth, so what /auth needs to finish waits in sessionStorage, which
 * stays with the tab: the PKCE verifier, the state to check, and where to go.
 * Phones keep these in memory while the sheet is open.
 */
export type PendingSignIn = {
  state: string;
  codeVerifier: string;
  /** Where the person started: errors go back there. */
  from: 'sign-in' | 'invite' | 'setup';
  /** The invite being used, so an error can show the invite again. */
  invite?: string;
};

const KEY = 'teimerr.pending-sign-in';

export function savePendingSignIn(pending: PendingSignIn): void {
  tabStorage.set(KEY, JSON.stringify(pending));
}

/** The sign-in in progress, removed so a reload can't finish it twice. */
export function takePendingSignIn(): PendingSignIn | null {
  const raw = tabStorage.get(KEY);
  tabStorage.remove(KEY);
  if (raw === null) return null;
  try {
    const pending = JSON.parse(raw) as Partial<PendingSignIn>;
    if (
      typeof pending.state === 'string' &&
      typeof pending.codeVerifier === 'string' &&
      (pending.from === 'sign-in' || pending.from === 'invite' || pending.from === 'setup') &&
      (pending.invite === undefined || typeof pending.invite === 'string')
    ) {
      return pending as PendingSignIn;
    }
  } catch {
    // Unreadable: start again.
  }
  return null;
}

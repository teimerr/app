import { createApiClient, type ApiClient } from '@teimerr/api-client';
import { Platform } from 'react-native';

import { oneTabAtATime } from './browser';
import { stopReportingErrors } from './error-reporting';
import { OAuthError, OfflineError, SignedOutError } from './errors';
import { refreshTokens, revokeToken, type Tokens } from './oauth';
import { createQueryClient, openSessionCache, removeSessionCache } from './query';
import { serverUnreachable } from './reachability';
import { registerTaskMutations } from './tasks';
import {
  clearSession,
  loadSession,
  matchesSession,
  newSessionId,
  saveSession,
  watchSession,
  type StoredSession,
} from './token-store';

const REFRESH_MARGIN_MS = 60_000;
const WEB_RACE_RETRY_MS = 500;
const SESSION_LOCK = 'teimerr-refresh';

/** One login owns its API client, query cache and any queued changes. */
export class Session {
  readonly api: ApiClient;
  readonly queryClient = createQueryClient();
  readonly id: string;
  readonly server: string;
  private refreshToken: string | undefined;
  private access: { token: string; expiresAt: number } | null = null;
  private refreshing: Promise<string> | null = null;
  private ended = false;
  private readonly stopCache: () => void;
  private readonly stopWatching: () => void;

  constructor(
    stored: StoredSession,
    private readonly onEnded: (session: Session, remote: boolean) => void,
  ) {
    this.id = stored.id;
    this.server = stored.server;
    this.refreshToken = stored.refreshToken;
    this.api = createApiClient({ baseUrl: this.server, fetch: (request) => this.authorizedFetch(request) });
    registerTaskMutations(this.queryClient, this.api);
    this.stopCache = openSessionCache(this.queryClient, this.id, () => matchesSession(this.id));
    this.stopWatching = watchSession(() => {
      if (!matchesSession(this.id)) this.expire();
    });
  }

  /** Tokens from a fresh exchange, whose session marker has already been saved. */
  useTokens(tokens: Tokens): void {
    this.access = { token: tokens.accessToken, expiresAt: Date.now() + tokens.expiresIn * 1000 };
  }

  async accessToken(): Promise<string> {
    this.requireActive();
    if (this.access !== null && Date.now() < this.access.expiresAt - REFRESH_MARGIN_MS) {
      return this.access.token;
    }
    return this.refresh();
  }

  async refresh(): Promise<string> {
    this.requireActive();
    this.refreshing ??= this.refreshOnce().finally(() => {
      this.refreshing = null;
    });
    return this.refreshing;
  }

  /** Clear the device credential before reporting sign-out. Revocation is best effort. */
  async signOut(): Promise<void> {
    const token = this.access !== null && Date.now() < this.access.expiresAt
      ? this.access.token
      : undefined;
    this.close();
    await clearSession(this.id);
    this.onEnded(this, false);

    if (Platform.OS === 'web') {
      void this.revokeWebSession(token).catch(() => undefined);
    } else if (this.refreshToken !== undefined) {
      void revokeToken(this.server, this.refreshToken);
    }
  }

  /** Stop using this session before replacing its credentials. */
  close(): void {
    if (this.ended) return;
    this.ended = true;
    this.access = null;
    stopReportingErrors();
    this.stopWatching();
    this.stopCache();
    this.queryClient.clear();
    removeSessionCache(this.id);
  }

  private expire(): void {
    this.close();
    void clearSession(this.id).catch(() => undefined);
    this.onEnded(this, true);
  }

  private requireActive(): void {
    if (this.ended) throw new SignedOutError();
    if (!matchesSession(this.id)) {
      this.expire();
      throw new SignedOutError();
    }
  }

  private async refreshOnce(): Promise<string> {
    const refresh = async () => {
      this.requireActive();
      return refreshTokens(this.server, this.refreshToken);
    };
    let tokens: Tokens;

    try {
      tokens = await acrossTabs(refresh);
    } catch (error) {
      if (!(error instanceof OAuthError) || error.code !== 'invalid_grant') throw error;
      if (!this.ended) this.expire();
      throw new SignedOutError();
    }

    this.requireActive();
    if (Platform.OS === 'web' && newSessionId(tokens.accessToken) !== this.id) {
      // The shared cookie can change between the marker check and the request.
      this.expire();
      throw new SignedOutError();
    }
    if (Platform.OS !== 'web' && tokens.refreshToken !== undefined) {
      this.refreshToken = tokens.refreshToken;
      await saveSession({ server: this.server, id: this.id, refreshToken: tokens.refreshToken });
      this.requireActive();
    }
    this.useTokens(tokens);
    return tokens.accessToken;
  }

  private async revokeWebSession(token: string | undefined): Promise<void> {
    const credential = token ?? await oneTabAtATime(SESSION_LOCK, async () => {
      if ((await loadSession()) !== null) return undefined;
      const refreshed = await refreshTokens(this.server, undefined);
      return newSessionId(refreshed.accessToken) === this.id ? refreshed.accessToken : undefined;
    });
    if (credential !== undefined) await revokeToken(this.server, credential);
  }

  private async authorizedFetch(request: Request): Promise<Response> {
    try {
      const retry = request.clone();
      const token = await this.accessToken();
      this.requireActive();
      request.headers.set('Authorization', `Bearer ${token}`);
      const response = await send(request);
      this.requireActive();
      if (response.status !== 401) return response;

      const fresh = await this.refresh();
      this.requireActive();
      retry.headers.set('Authorization', `Bearer ${fresh}`);
      const retried = await send(retry);
      this.requireActive();
      return retried;
    } catch (error) {
      if (!this.ended && error instanceof OfflineError) serverUnreachable(this.server);
      throw error;
    }
  }
}

async function send(request: Request): Promise<Response> {
  try {
    return await fetch(request);
  } catch {
    throw new OfflineError();
  }
}

async function acrossTabs(refresh: () => Promise<Tokens>): Promise<Tokens> {
  if (Platform.OS !== 'web') return refresh();
  try {
    return await oneTabAtATime(SESSION_LOCK, refresh);
  } catch (error) {
    if (!(error instanceof OAuthError) || error.code !== 'invalid_grant') throw error;
    // A concurrent refresh can spend the cookie before the new one arrives.
    await new Promise((resolve) => setTimeout(resolve, WEB_RACE_RETRY_MS));
    return oneTabAtATime(SESSION_LOCK, refresh);
  }
}

/** Keep the shared cookie and session marker in the same order where Web Locks are available. */
export function exchangeSession<T>(exchange: () => Promise<T>): Promise<T> {
  return oneTabAtATime(SESSION_LOCK, exchange);
}

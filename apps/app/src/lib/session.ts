import { createApiClient, type ApiClient } from '@teimerr/api-client';
import { Platform } from 'react-native';

import { oneTabAtATime } from './browser';
import { OAuthError, OfflineError, SignedOutError } from './errors';
import { refreshTokens, revokeToken, type Tokens } from './oauth';
import { serverUnreachable } from './reachability';
import { clearSession, saveSession } from './token-store';

// Refresh this long before the access token expires, so requests don't race its end.
const REFRESH_MARGIN_MS = 60_000;
// A web tab whose refresh lost a race with another tab tries once more, after this.
const WEB_RACE_RETRY_MS = 500;

/**
 * One signed-in device session on one server (decision 0021): its tokens and
 * an API client that uses them.
 *
 * The access token lives in memory and is refreshed shortly before it expires,
 * or when the server answers 401. Refreshes are one at a time. A refused
 * refresh means the session ended (signed out elsewhere, expired, account
 * deleted): the session calls `onEnded` and the app shows sign-in. A phone
 * saves each new refresh token before using it, because the server revokes a
 * session whose old refresh token comes back.
 */
export class Session {
  readonly api: ApiClient;
  private access: { token: string; expiresAt: number } | null = null;
  private refreshing: Promise<string> | null = null;
  private ended = false;

  constructor(
    readonly server: string,
    private refreshToken: string | undefined,
    private readonly onEnded: () => void,
  ) {
    this.api = createApiClient({ baseUrl: server, fetch: (request) => this.authorizedFetch(request) });
  }

  /** A session that just signed in, its tokens saved. */
  static async start(server: string, tokens: Tokens, onEnded: () => void): Promise<Session> {
    const session = new Session(server, tokens.refreshToken, onEnded);
    await session.keep(tokens);
    return session;
  }

  /** A valid access token, refreshed first if it is about to expire. */
  async accessToken(): Promise<string> {
    if (this.access !== null && Date.now() < this.access.expiresAt - REFRESH_MARGIN_MS) {
      return this.access.token;
    }
    return this.refresh();
  }

  /**
   * New tokens now. Throws SignedOutError if the session ended, OfflineError
   * if the server can't be reached (the session stays: try again later).
   */
  refresh(): Promise<string> {
    if (this.ended) return Promise.reject(new SignedOutError());
    this.refreshing ??= this.refreshOnce().finally(() => {
      this.refreshing = null;
    });
    return this.refreshing;
  }

  /** Sign out here and on the server. */
  async signOut(): Promise<void> {
    // The web app can't send its refresh token (a cookie for /oauth/token
    // only), so it revokes the session with an access token, fetched if
    // needed. Offline, the session stays on the server until it expires.
    const token =
      Platform.OS === 'web' ? await this.accessToken().catch(() => undefined) : this.refreshToken;
    this.end();
    if (token !== undefined) await revokeToken(this.server, token);
    await clearSession();
  }

  /** Forget the session without telling the server: it ended there already. */
  end(): void {
    if (this.ended) return;
    this.ended = true;
    this.access = null;
    this.onEnded();
  }

  private async refreshOnce(): Promise<string> {
    let tokens: Tokens;
    try {
      tokens = await acrossTabs(() => refreshTokens(this.server, this.refreshToken));
    } catch (error) {
      // invalid_grant: the refresh token is spent or its session ended. Any
      // other answer leaves the session for a later try.
      if (!(error instanceof OAuthError) || error.code !== 'invalid_grant') throw error;
      await clearSession();
      this.end();
      throw new SignedOutError();
    }
    await this.keep(tokens);
    return tokens.accessToken;
  }

  private async keep(tokens: Tokens): Promise<void> {
    if (tokens.refreshToken !== undefined) {
      this.refreshToken = tokens.refreshToken;
      await saveSession({ server: this.server, refreshToken: tokens.refreshToken });
    } else if (Platform.OS === 'web') {
      await saveSession({ server: this.server });
    }
    this.access = { token: tokens.accessToken, expiresAt: Date.now() + tokens.expiresIn * 1000 };
  }

  private async authorizedFetch(request: Request): Promise<Response> {
    try {
      const retry = request.clone();
      request.headers.set('Authorization', `Bearer ${await this.accessToken()}`);
      const response = await send(request);
      if (response.status !== 401 || this.ended) return response;
      // The token was refused before it expired: the session may have ended.
      retry.headers.set('Authorization', `Bearer ${await this.refresh()}`);
      return await send(retry);
    } catch (error) {
      if (error instanceof OfflineError) serverUnreachable(this.server);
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

/**
 * Web tabs share one refresh cookie, and each refresh replaces it. A tab that
 * refreshes with a cookie another tab just used is refused, though the
 * session is fine. Tabs refresh one after another; where the browser can't
 * arrange that, a refused refresh is tried once more with the new cookie.
 */
async function acrossTabs(refresh: () => Promise<Tokens>): Promise<Tokens> {
  if (Platform.OS !== 'web') return refresh();
  try {
    return await oneTabAtATime('teimerr-refresh', refresh);
  } catch (error) {
    if (!(error instanceof OAuthError)) throw error;
    await new Promise((resolve) => setTimeout(resolve, WEB_RACE_RETRY_MS));
    return refresh();
  }
}

import { encodeQuery, type LoginMethod } from '@teimerr/core';
import { AuthRequest, CodeChallengeMethod, type AuthDiscoveryDocument } from 'expo-auth-session';
import { Platform } from 'react-native';

import { OAuthError, OfflineError } from './errors';
import { readTokenAnswer } from './token-response';

/**
 * Talking to a Teimerr server's OAuth endpoints (decision 0019): the app is a
 * public client, so PKCE protects its codes. The person signs in at the login
 * provider in a sheet over the app (native) or in the same tab (web).
 */

/** The server's fixed clients, one per platform (`teimerr.web.oauth.clients`). */
export const CLIENT_ID = Platform.select({
  ios: 'teimerr-ios',
  android: 'teimerr-android',
  default: 'teimerr-web',
});

export function redirectUri(server: string): string {
  return Platform.OS === 'web' ? `${server}/auth` : 'teimerr://auth';
}

/** Where the sign-in starts; the token and revocation endpoints are called directly below. */
export function discovery(server: string): AuthDiscoveryDocument {
  return { authorizationEndpoint: `${server}/oauth/authorize` };
}

export type SignInRequest = {
  server: string;
  method: LoginMethod;
  /** An invite code, for signing up on an invite-only server. */
  invite?: string;
  /** A setup code: the sign-in tests the provider the setup screen entered. */
  setupCode?: string;
};

/** The authorization request, with a new PKCE verifier and state. */
export function authorizationRequest(request: SignInRequest): AuthRequest {
  const extraParams: Record<string, string> = { login_method: request.method };
  if (request.invite !== undefined) extraParams['invite'] = request.invite;
  if (request.setupCode !== undefined) extraParams['setup_code'] = request.setupCode;
  return new AuthRequest({
    clientId: CLIENT_ID,
    redirectUri: redirectUri(request.server),
    usePKCE: true,
    codeChallengeMethod: CodeChallengeMethod.S256,
    scopes: [],
    extraParams,
  });
}

export type Tokens = {
  accessToken: string;
  /** Seconds from now. */
  expiresIn: number;
  /** Native only: the web app's refresh token stays in an httpOnly cookie. */
  refreshToken: string | undefined;
};

async function tokenRequest(server: string, form: Record<string, string | undefined>): Promise<Tokens> {
  let response: Response;
  try {
    response = await fetch(`${server}/oauth/token`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/x-www-form-urlencoded',
        Accept: 'application/json',
      },
      body: encodeQuery({ client_id: CLIENT_ID, ...form }),
      // The web app's refresh token is a cookie that only /oauth/token receives.
      credentials: 'same-origin',
    });
  } catch {
    throw new OfflineError();
  }
  const answer = readTokenAnswer(response.status, await response.json().catch(() => null));
  switch (answer.kind) {
    case 'tokens':
      return {
        accessToken: answer.body.access_token,
        expiresIn: answer.body.expires_in,
        refreshToken: answer.body.refresh_token,
      };
    case 'refused':
      throw new OAuthError(answer.error, answer.description);
    case 'unavailable':
      throw new OfflineError();
  }
}

/** Swap the one-time code from the redirect for tokens. */
export function exchangeCode(
  server: string,
  code: { code: string; codeVerifier: string; deviceName: string },
): Promise<Tokens> {
  return tokenRequest(server, {
    grant_type: 'authorization_code',
    code: code.code,
    redirect_uri: redirectUri(server),
    code_verifier: code.codeVerifier,
    device_name: code.deviceName,
  });
}

/** New tokens. The web app leaves out the refresh token; its cookie carries it. */
export function refreshTokens(server: string, refreshToken: string | undefined): Promise<Tokens> {
  return tokenRequest(server, { grant_type: 'refresh_token', refresh_token: refreshToken });
}

/** Sign the session out on the server. Best effort: the app forgets its tokens either way. */
export async function revokeToken(server: string, token: string): Promise<void> {
  try {
    await fetch(`${server}/oauth/revoke`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
      body: encodeQuery({ client_id: CLIENT_ID, token }),
      // The explicit token identifies the session. Leave any newer session's
      // cookie alone, even if another tab signs in while revocation runs.
      credentials: 'omit',
    });
  } catch {
    // Offline: the session expires on the server when it isn't refreshed.
  }
}

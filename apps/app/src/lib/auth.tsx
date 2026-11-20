import { useIsRestoring, useQueryClient } from '@tanstack/react-query';
import { createContext, use, useEffect, useRef, useState, type ReactNode } from 'react';
import { Platform } from 'react-native';

import { isReturningFromSignIn, leaveFor } from './browser';
import { deviceName } from './device-name';
import { stopReportingErrors } from './error-reporting';
import { OAuthError } from './errors';
import { authorizationRequest, discovery, exchangeCode, type SignInRequest } from './oauth';
import { savePendingSignIn, takePendingSignIn, type PendingSignIn } from './pending-sign-in';
import { clearCache } from './query';
import { webServer } from './server-info';
import { Session } from './session';
import { registerTaskMutations } from './tasks';
import { clearSession, loadSession } from './token-store';

export type AuthState =
  | { status: 'loading' }
  | { status: 'signed-out'; notice?: string }
  | { status: 'signed-in'; session: Session };

export type SignInOrigin = PendingSignIn['from'];

/** A web sign-in that came back with an error, and the screen it started from. */
export class WebSignInError extends OAuthError {
  constructor(
    code: string,
    description: string | undefined,
    readonly from: SignInOrigin,
    readonly invite?: string,
  ) {
    super(code, description);
    this.name = 'WebSignInError';
  }
}

type Auth = {
  state: AuthState;
  /**
   * Sign in at a server's login provider. Phones open a sheet over the app and
   * resolve once signed in, or with 'cancelled'. The web tab leaves for the
   * provider and comes back to /auth, which calls `finishWebSignIn`.
   */
  signIn: (request: SignInRequest, from?: SignInOrigin) => Promise<'signed-in' | 'cancelled'>;
  /** /auth on the web: swap the code for tokens. Where the sign-in started. */
  finishWebSignIn: (params: Record<string, string | undefined>) => Promise<SignInOrigin>;
  signOut: () => Promise<void>;
};

const AuthContext = createContext<Auth | null>(null);

export function useAuth(): Auth {
  const auth = use(AuthContext);
  if (auth === null) throw new Error('useAuth needs an AuthProvider above it');
  return auth;
}

/** The signed-in session, or null. */
export function useSession(): Session | null {
  const { state } = useAuth();
  return state.status === 'signed-in' ? state.session : null;
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const [state, setState] = useState<AuthState>({ status: 'loading' });
  const current = useRef<Session | null>(null);

  // The session ended on the server: signed out elsewhere, expired, or the account deleted.
  const ended = (session: Session) => {
    if (current.current !== session) return;
    current.current = null;
    stopReportingErrors();
    void clearCache();
    setState({ status: 'signed-out', notice: 'You were signed out.' });
  };

  const begin = (session: Session) => {
    const previous = current.current;
    current.current = session;
    previous?.end();
    registerTaskMutations(queryClient, session.api);
    setState({ status: 'signed-in', session });
  };

  // Changes made offline in an earlier run wait in the cache. They resume once
  // the cache is read back and a session has said how to send them.
  const restoring = useIsRestoring();
  useEffect(() => {
    if (!restoring && state.status === 'signed-in') void queryClient.resumePausedMutations();
  }, [restoring, state, queryClient]);

  const signedOutUnlessStarted = () => {
    setState((now) => (now.status === 'loading' ? { status: 'signed-out' } : now));
  };

  useEffect(() => {
    let cancelled = false;
    const restore = async () => {
      // On the web, /auth is finishing a sign-in; it starts the session itself.
      if (isReturningFromSignIn()) return;
      const stored = await loadSession();
      if (cancelled) return;
      if (stored === null || (Platform.OS === 'web' && stored.server !== webServer())) {
        signedOutUnlessStarted();
        return;
      }
      // Tokens refresh when first needed, so an offline start shows the cache.
      // A refused refresh then signs the app out (`ended`).
      const session: Session = new Session(stored.server, stored.refreshToken, () => ended(session));
      begin(session);
    };
    restore().catch(() => {
      // Secure storage can fail to read, such as after Android restores a
      // backup without its keys. Start signed out rather than wait forever.
      void clearSession().catch(() => undefined);
      if (!cancelled) signedOutUnlessStarted();
    });
    return () => {
      cancelled = true;
    };
    // Runs once, when the app starts.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const startSession = async (server: string, code: string, codeVerifier: string) => {
    const tokens = await exchangeCode(server, { code, codeVerifier, deviceName: deviceName() });
    // Another account's cache must not show, nor its paused changes go out.
    await clearCache();
    const session: Session = await Session.start(server, tokens, () => ended(session));
    begin(session);
  };

  const signIn: Auth['signIn'] = async (request, from = 'sign-in') => {
    const authRequest = authorizationRequest(request);
    if (Platform.OS === 'web') {
      const url = await authRequest.makeAuthUrlAsync(discovery(request.server));
      savePendingSignIn({
        state: authRequest.state,
        codeVerifier: authRequest.codeVerifier ?? '',
        from,
        ...(request.invite === undefined ? {} : { invite: request.invite }),
      });
      leaveFor(url);
      // The tab is leaving for the login provider.
      return new Promise<never>(() => undefined);
    }
    const result = await authRequest.promptAsync(discovery(request.server));
    if (result.type === 'error') {
      throw new OAuthError(result.params['error'] ?? 'server_error', result.params['error_description']);
    }
    if (result.type !== 'success') return 'cancelled';
    checkIssuer(result.params['iss'], request.server);
    const code = result.params['code'];
    if (code === undefined || authRequest.codeVerifier === undefined) {
      throw new OAuthError('invalid_response', 'The server sent no sign-in code.');
    }
    await startSession(request.server, code, authRequest.codeVerifier);
    return 'signed-in';
  };

  const finishWebSignIn: Auth['finishWebSignIn'] = async (params) => {
    try {
      const pending = takePendingSignIn();
      if (pending === null || params['state'] !== pending.state) {
        throw new WebSignInError(
          'invalid_request',
          'This sign-in expired or was started in another tab. Start again.',
          'sign-in',
        );
      }
      const error = params['error'];
      if (error !== undefined) {
        throw new WebSignInError(error, params['error_description'], pending.from, pending.invite);
      }
      const server = webServer();
      checkIssuer(params['iss'], server);
      const code = params['code'];
      if (code === undefined) {
        throw new WebSignInError(
          'invalid_response',
          'The server sent no sign-in code.',
          pending.from,
          pending.invite,
        );
      }
      try {
        await startSession(server, code, pending.codeVerifier);
      } catch (cause) {
        if (cause instanceof OAuthError) {
          throw new WebSignInError(cause.code, cause.description, pending.from, pending.invite);
        }
        throw cause;
      }
      return pending.from;
    } finally {
      signedOutUnlessStarted();
    }
  };

  const signOut = async () => {
    const session = current.current;
    if (session === null) return;
    current.current = null;
    stopReportingErrors();
    setState({ status: 'signed-out' });
    await clearCache();
    await session.signOut();
  };

  return <AuthContext value={{ state, signIn, finishWebSignIn, signOut }}>{children}</AuthContext>;
}

/** RFC 9207: the code must come from the server the app asked, not one posing as it. */
function checkIssuer(issuer: string | undefined, server: string): void {
  if (issuer !== undefined && issuer !== server) {
    throw new OAuthError('invalid_response', 'The sign-in came back from a different server.');
  }
}

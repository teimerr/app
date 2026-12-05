import { QueryClientProvider } from '@tanstack/react-query';
import { createContext, use, useEffect, useRef, useState, type ReactNode } from 'react';
import { Platform } from 'react-native';

import { isReturningFromSignIn, leaveFor } from './browser';
import { deviceName } from './device-name';
import { OAuthError } from './errors';
import { authorizationRequest, discovery, exchangeCode, type SignInRequest } from './oauth';
import { savePendingSignIn, takePendingSignIn, type PendingSignIn } from './pending-sign-in';
import { createQueryClient, removeLegacyCache, removeSessionCache } from './query';
import { webServer } from './server-info';
import { exchangeSession, Session } from './session';
import { loadSession, matchesSession, newSessionId, saveSession } from './token-store';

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
  const [anonymousQueries] = useState(createQueryClient);
  const [state, setState] = useState<AuthState>({ status: 'loading' });
  const current = useRef<Session | null>(null);

  const ended = (session: Session, remote: boolean) => {
    if (current.current !== session) return;
    current.current = null;
    setState(remote ? { status: 'signed-out', notice: 'You were signed out.' } : { status: 'signed-out' });
  };

  const begin = (session: Session) => {
    current.current = session;
    setState({ status: 'signed-in', session });
  };

  useEffect(() => {
    if (state.status === 'signed-in') void state.session.queryClient.resumePausedMutations();
  }, [state]);

  const signedOutUnlessStarted = () => {
    setState((now) => (now.status === 'loading' ? { status: 'signed-out' } : now));
  };

  useEffect(() => {
    let cancelled = false;
    const restore = async () => {
      removeLegacyCache();
      // On the web, /auth is finishing a sign-in; it starts the session itself.
      if (isReturningFromSignIn()) return;
      const stored = await loadSession();
      if (cancelled) return;
      if (
        stored === null ||
        (Platform.OS === 'web' && (stored.server !== webServer() || !matchesSession(stored.id)))
      ) {
        signedOutUnlessStarted();
        return;
      }
      // Tokens refresh when first needed, so an offline start shows the cache.
      // A refused refresh then signs the app out (`ended`).
      begin(new Session(stored, ended));
    };
    restore().catch(() => {
      // Secure storage can fail to read, such as after Android restores a
      // backup without its keys. Start signed out rather than wait forever.
      if (!cancelled) signedOutUnlessStarted();
    });
    return () => {
      cancelled = true;
    };
  }, []);

  const startSession = (server: string, code: string, codeVerifier: string) =>
    exchangeSession(async () => {
      const previous = await loadSession();
      const tokens = await exchangeCode(server, { code, codeVerifier, deviceName: deviceName() });
      const id = newSessionId(tokens.accessToken);
      if (id === null) {
        throw new OAuthError('invalid_response', 'The server sent no session ID.');
      }

      const replaced = current.current;
      replaced?.close();
      const stored = { id, server, refreshToken: tokens.refreshToken };
      try {
        await saveSession(stored);
      } catch (error) {
        if (replaced !== null) ended(replaced, true);
        throw error;
      }
      if (previous !== null && previous.id !== id) removeSessionCache(previous.id);

      const session = new Session(stored, ended);
      session.useTokens(tokens);
      begin(session);
    });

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
        // The server uses bare /auth to restart a lost flow. Only use the
        // pending sign-in to find the screen, since there is no code to exchange.
        const restart = Object.keys(params).length === 0 ? pending : null;
        throw new WebSignInError(
          'invalid_request',
          'This sign-in expired or was started in another tab. Start again.',
          restart?.from ?? 'sign-in',
          restart?.invite,
        );
      }
      const server = webServer();
      try {
        checkIssuer(params['iss'], server);
        const error = params['error'];
        if (error !== undefined) throw new OAuthError(error, params['error_description']);
        const code = params['code'];
        if (code === undefined) {
          throw new OAuthError('invalid_response', 'The server sent no sign-in code.');
        }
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
    await current.current?.signOut();
  };

  const queryClient = state.status === 'signed-in' ? state.session.queryClient : anonymousQueries;
  return (
    <AuthContext value={{ state, signIn, finishWebSignIn, signOut }}>
      <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
    </AuthContext>
  );
}

/** RFC 9207: the callback must identify the selected server before code exchange. */
function checkIssuer(issuer: string | undefined, server: string): void {
  if (issuer !== server) {
    throw new OAuthError('invalid_response', 'The sign-in came back without the expected server address.');
  }
}

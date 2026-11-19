/** The server can't be reached: offline, or the server is down. */
export class OfflineError extends Error {
  constructor() {
    super('Can’t reach the server. Check the connection and try again.');
    this.name = 'OfflineError';
  }
}

/** An OAuth error from the server (RFC 6749 §5.2), with its description for people. */
export class OAuthError extends Error {
  constructor(
    readonly code: string,
    readonly description: string | undefined,
  ) {
    super(description ?? `Signing in failed (${code}).`);
    this.name = 'OAuthError';
  }
}

/** The session ended: revoked on another device, expired, or the account was deleted. */
export class SignedOutError extends Error {
  constructor() {
    super('You were signed out.');
    this.name = 'SignedOutError';
  }
}

/** An API error, with the problem's detail (RFC 9457) when the server sent one. */
export class ApiProblemError extends Error {
  constructor(
    readonly status: number,
    detail: string | undefined,
  ) {
    super(detail ?? `The server answered ${status}.`);
    this.name = 'ApiProblemError';
  }
}

/** What to show a person for an error: our own messages, or a general one. */
export function messageFor(error: unknown): string {
  if (
    error instanceof OfflineError ||
    error instanceof OAuthError ||
    error instanceof SignedOutError ||
    error instanceof ApiProblemError
  ) {
    return error.message;
  }
  return 'Something went wrong. Try again.';
}

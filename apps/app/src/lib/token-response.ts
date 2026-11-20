/**
 * What an answer from /oauth/token means. Pure, so it runs in unit tests;
 * `oauth.ts` calls it.
 */
export type TokenBody = { access_token: string; expires_in: number; refresh_token?: string };

export type TokenAnswer =
  | { kind: 'tokens'; body: TokenBody }
  /** The server refused the grant (RFC 6749 §5.2): the code or refresh token is no good. */
  | { kind: 'refused'; error: string; description: string | undefined }
  /** Something else answered, or the server is struggling: try again later. */
  | { kind: 'unavailable' };

export function readTokenAnswer(status: number, body: unknown): TokenAnswer {
  if (status >= 200 && status < 300 && isTokenBody(body)) return { kind: 'tokens', body };
  // Only the server's own refusal says the grant is bad. A captive portal's
  // page, a proxy's 403 or a 429 is something in the way.
  if ((status === 400 || status === 401) && isErrorBody(body)) {
    return { kind: 'refused', error: body.error, description: body.error_description };
  }
  return { kind: 'unavailable' };
}

function isTokenBody(body: unknown): body is TokenBody {
  if (typeof body !== 'object' || body === null) return false;
  const fields = body as Record<string, unknown>;
  return (
    typeof fields['access_token'] === 'string' &&
    typeof fields['expires_in'] === 'number' &&
    (fields['refresh_token'] === undefined || typeof fields['refresh_token'] === 'string')
  );
}

function isErrorBody(body: unknown): body is { error: string; error_description?: string } {
  if (typeof body !== 'object' || body === null) return false;
  const fields = body as Record<string, unknown>;
  return (
    typeof fields['error'] === 'string' &&
    (fields['error_description'] === undefined || typeof fields['error_description'] === 'string')
  );
}

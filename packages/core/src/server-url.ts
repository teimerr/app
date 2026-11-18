/** The hosted instance. The only place the app may name a Teimerr hostname. */
export const DEFAULT_SERVER_URL = 'https://cloud.teimerr.app';

export class InvalidServerUrlError extends Error {
  constructor(readonly input: string) {
    super(`Not a server address: ${JSON.stringify(input)}`);
    this.name = 'InvalidServerUrlError';
  }
}

const SERVER_ADDRESS = /^(?:(https?):\/\/)?(\[[0-9a-f:.]+\]|[a-z0-9.-]+)(?::(\d{1,5}))?(?:[/?#].*)?$/i;
const HOST_LABEL = /^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/;
const DEFAULT_PORT = { http: 80, https: 443 } as const;

/**
 * Turns what a user typed as their server address into an origin,
 * e.g. "Cloud.Teimerr.app/" -> "https://cloud.teimerr.app".
 * A missing scheme means https. Paths, queries and fragments are dropped,
 * because the web app, API and login share one origin.
 */
export function normalizeServerUrl(input: string): string {
  const match = SERVER_ADDRESS.exec(input.trim());
  if (match === null) throw new InvalidServerUrlError(input);

  const scheme = (match[1] ?? 'https').toLowerCase() as keyof typeof DEFAULT_PORT;
  const host = (match[2] ?? '').toLowerCase();
  const port = match[3] === undefined ? DEFAULT_PORT[scheme] : Number(match[3]);

  const validHost = host.startsWith('[') || host.split('.').every((label) => HOST_LABEL.test(label));
  if (!validHost || port < 1 || port > 65535) throw new InvalidServerUrlError(input);

  return port === DEFAULT_PORT[scheme] ? `${scheme}://${host}` : `${scheme}://${host}:${port}`;
}

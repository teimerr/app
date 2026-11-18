/** The hosted instance, the default server address in the app. */
// eslint-disable-next-line no-restricted-syntax -- the one place that names the hosted server
export const DEFAULT_SERVER_URL = 'https://cloud.teimerr.app';

export class InvalidServerUrlError extends Error {
  constructor(readonly input: string) {
    super(`Not a server address: ${JSON.stringify(input)}`);
    this.name = 'InvalidServerUrlError';
  }
}

// scheme://  host or [ipv6]  :port  /path?query#fragment
const SERVER_ADDRESS = /^(?:([a-z][a-z0-9+.-]*):\/\/)?(\[[^\]]*\]|[^/?#:[\]]*)(?::(\d{1,5}))?([/?#].*)?$/i;
const HOST_LABEL = /^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/;
const DEFAULT_PORT = new Map([
  ['http', 80],
  ['https', 443],
]);

/**
 * Turns what a user typed as their server address into an origin,
 * e.g. "Cloud.Teimerr.app/" -> "https://cloud.teimerr.app".
 * A missing scheme means https. Paths, queries and fragments are dropped,
 * because the web app, API and login share one origin. Anything that isn't
 * clearly a host is rejected rather than guessed at.
 */
export function normalizeServerUrl(input: string): string {
  const match = SERVER_ADDRESS.exec(input.trim());
  if (match === null) throw new InvalidServerUrlError(input);
  const [, rawScheme = 'https', rawHost = '', rawPort, rest = ''] = match;

  const scheme = rawScheme.toLowerCase();
  const host = rawHost.toLowerCase();
  const defaultPort = DEFAULT_PORT.get(scheme);
  const port = rawPort === undefined ? defaultPort : Number(rawPort);

  const valid =
    defaultPort !== undefined &&
    port !== undefined &&
    port >= 1 &&
    port <= 65535 &&
    isValidHost(host) &&
    // "http//example.org" is a mistyped scheme, not a host called "http".
    !DEFAULT_PORT.has(host) &&
    !rest.startsWith('//');
  if (!valid) throw new InvalidServerUrlError(input);

  return port === defaultPort ? `${scheme}://${host}` : `${scheme}://${host}:${port}`;
}

function isValidHost(host: string): boolean {
  if (host.startsWith('[')) return host.endsWith(']') && isIpv6(host.slice(1, -1));
  const labels = host.split('.');
  // A host ending in a number is an IPv4 address, as browsers read it.
  if (/^\d+$/.test(labels.at(-1) ?? '')) return isIpv4(host);
  return labels.every((label) => HOST_LABEL.test(label));
}

function isIpv4(address: string): boolean {
  const parts = address.split('.');
  return parts.length === 4 && parts.every((part) => /^(?:0|[1-9]\d{0,2})$/.test(part) && Number(part) <= 255);
}

function isIpv6(address: string): boolean {
  const halves = address.split('::');
  if (halves.length > 2) return false;
  const groups = halves.flatMap((half) => (half === '' ? [] : half.split(':')));
  const last = groups.at(-1);
  const endsInIpv4 = last?.includes('.') ?? false;
  if (endsInIpv4 && !isIpv4(last ?? '')) return false;
  const hexGroups = endsInIpv4 ? groups.slice(0, -1) : groups;
  if (!hexGroups.every((group) => /^[0-9a-f]{1,4}$/.test(group))) return false;
  const groupCount = hexGroups.length + (endsInIpv4 ? 2 : 0);
  return halves.length === 2 ? groupCount < 8 : groupCount === 8;
}

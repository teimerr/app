/**
 * Query strings and form bodies, built and read the same way on phones and on
 * the web. React Native's URL and URLSearchParams only approximate the
 * standard (see the ESLint rule against the global URL), so these don't use them.
 */

/** `{ a: '1', b: 'x y' }` -> `a=1&b=x%20y`. Undefined values are left out. */
export function encodeQuery(params: Record<string, string | undefined>): string {
  return Object.entries(params)
    .filter((entry): entry is [string, string] => entry[1] !== undefined)
    .map(([name, value]) => `${encodeURIComponent(name)}=${encodeURIComponent(value)}`)
    .join('&');
}

/**
 * The parameters of a URL's query string, or of a bare query string. The first
 * value of a repeated name wins, and `+` reads as a space, as in a form.
 */
export function decodeQuery(urlOrQuery: string): Record<string, string> {
  const withoutFragment = urlOrQuery.split('#', 1)[0] ?? '';
  const start = withoutFragment.indexOf('?');
  const query = start === -1 ? withoutFragment : withoutFragment.slice(start + 1);
  const params: Record<string, string> = {};
  for (const pair of query.split('&')) {
    if (pair === '') continue;
    const [rawName = '', ...rest] = pair.split('=');
    const name = decode(rawName);
    if (name !== undefined && !Object.hasOwn(params, name)) {
      const value = decode(rest.join('='));
      if (value !== undefined) params[name] = value;
    }
  }
  return params;
}

function decode(component: string): string | undefined {
  try {
    return decodeURIComponent(component.replaceAll('+', ' '));
  } catch {
    return undefined;
  }
}

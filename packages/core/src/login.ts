/**
 * How people sign in to a server, and whether this app can talk to it.
 *
 * A server lists its login methods and versions in `GET /api/server-info`,
 * and that list decides. `CLOUD_LOGIN_METHODS` is only what the app shows for
 * Teimerr Cloud before Cloud's answer arrives, so the first screen isn't blank
 * (decision 0026). It never decides what a server accepts.
 */

/** The login methods this app knows how to offer. A newer server may list others. */
export type LoginMethod = 'google' | 'oidc' | 'apple';

const LABELS: Record<LoginMethod, string> = {
  google: 'Google',
  oidc: 'single sign-on',
  apple: 'Apple',
};

/** Cloud's methods, shipped with the app: Google now, Apple in Phase 1. */
export const CLOUD_LOGIN_METHODS: readonly LoginMethod[] = ['google'];

/** The methods of a server's list that this app can show, in the server's order. */
export function knownLoginMethods(methods: readonly string[]): LoginMethod[] {
  return methods.filter((method): method is LoginMethod => Object.hasOwn(LABELS, method));
}

/** "Continue with Google". */
export function loginMethodLabel(method: LoginMethod): string {
  return `Continue with ${LABELS[method]}`;
}

/** The API version this app speaks. */
export const API_VERSION = 'v1';

export type Compatibility =
  | { ok: true }
  | {
      ok: false;
      /** app-too-old: the server needs a newer app. api-unsupported: it speaks no API this app does. */
      problem: 'app-too-old' | 'api-unsupported';
    };

/** Whether this app version can use a server, from its server-info. */
export function checkCompatibility(
  info: { api_versions: readonly string[]; min_app_version: string },
  appVersion: string,
): Compatibility {
  if (compareVersions(appVersion, info.min_app_version) < 0) {
    return { ok: false, problem: 'app-too-old' };
  }
  if (!info.api_versions.includes(API_VERSION)) {
    return { ok: false, problem: 'api-unsupported' };
  }
  return { ok: true };
}

/**
 * Compares two release versions like "1.10.2" part by part, as numbers.
 * Missing parts count as 0, and anything after a "-" or "+" is ignored, so
 * "1.2" equals "1.2.0" and "1.2.0-beta.1" counts as "1.2.0".
 */
export function compareVersions(a: string, b: string): number {
  const parts = (version: string) =>
    (version.split(/[-+]/, 1)[0] ?? '').split('.').map((part) => Number.parseInt(part, 10) || 0);
  const [left, right] = [parts(a), parts(b)];
  for (let index = 0; index < Math.max(left.length, right.length); index += 1) {
    const difference = (left[index] ?? 0) - (right[index] ?? 0);
    if (difference !== 0) return Math.sign(difference);
  }
  return 0;
}

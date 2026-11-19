import { describe, expect, it } from 'vitest';

import {
  checkCompatibility,
  CLOUD_LOGIN_METHODS,
  compareVersions,
  knownLoginMethods,
  loginMethodLabel,
} from './login';

describe('login methods', () => {
  it('ships Google for Cloud', () => {
    expect(CLOUD_LOGIN_METHODS).toEqual(['google']);
  });

  it("keeps the server's order and drops methods this app can't offer", () => {
    expect(knownLoginMethods(['oidc', 'passkey', 'google', 'toString'])).toEqual([
      'oidc',
      'google',
    ]);
  });

  it('labels each method as a button', () => {
    expect(loginMethodLabel('google')).toBe('Continue with Google');
  });
});

describe('compatibility', () => {
  const info = { api_versions: ['v1'], min_app_version: '0.2.0' };

  it('accepts an app at least as new as the minimum', () => {
    expect(checkCompatibility(info, '0.2.0')).toEqual({ ok: true });
    expect(checkCompatibility(info, '0.10.0')).toEqual({ ok: true });
  });

  it('asks an older app to update', () => {
    expect(checkCompatibility(info, '0.1.9')).toEqual({ ok: false, problem: 'app-too-old' });
  });

  it('refuses a server that no longer speaks v1', () => {
    expect(checkCompatibility({ ...info, api_versions: ['v2'] }, '1.0.0')).toEqual({
      ok: false,
      problem: 'api-unsupported',
    });
  });

  it.each([
    ['1.2', '1.2.0', 0],
    ['1.10.0', '1.9.9', 1],
    ['1.2.0-beta.1', '1.2.0', 0],
    ['0.0.0', '0.0.1', -1],
    ['2', '10', -1],
  ])('compares %s with %s', (a, b, expected) => {
    expect(compareVersions(a, b)).toBe(expected);
  });
});

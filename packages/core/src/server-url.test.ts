import { describe, expect, it } from 'vitest';

import { DEFAULT_SERVER_URL, InvalidServerUrlError, normalizeServerUrl } from './server-url';

describe('normalizeServerUrl', () => {
  it.each([
    ['cloud.teimerr.app', 'https://cloud.teimerr.app'],
    ['  Cloud.Teimerr.APP/  ', 'https://cloud.teimerr.app'],
    ['HTTPS://Example.ORG', 'https://example.org'],
    ['https://tasks.example.org/some/path?x=1#y', 'https://tasks.example.org'],
    ['tasks.example.org?x=1', 'https://tasks.example.org'],
    ['http://192.168.1.20:8000', 'http://192.168.1.20:8000'],
    ['localhost:8000', 'https://localhost:8000'],
    ['[::1]:8000', 'https://[::1]:8000'],
    ['https://example.org:443', 'https://example.org'],
    ['http://example.org:80/', 'http://example.org'],
    ['http://example.org:443', 'http://example.org:443'],
  ])('%j -> %s', (input, expected) => {
    expect(normalizeServerUrl(input)).toBe(expected);
  });

  it.each([
    '',
    '   ',
    'not a url',
    'https://',
    'ftp://example.org',
    'user:secret@example.org',
    'example..org',
    '.example.org',
    '-example.org',
    'example.org:0',
    'example.org:99999',
  ])('rejects %j', (input) => {
    expect(() => normalizeServerUrl(input)).toThrow(InvalidServerUrlError);
  });

  it('leaves the default server unchanged', () => {
    expect(normalizeServerUrl(DEFAULT_SERVER_URL)).toBe(DEFAULT_SERVER_URL);
  });
});

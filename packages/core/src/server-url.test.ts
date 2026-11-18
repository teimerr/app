import { describe, expect, it } from 'vitest';

import { DEFAULT_SERVER_URL, InvalidServerUrlError, normalizeServerUrl } from './server-url';

describe('normalizeServerUrl', () => {
  it.each([
    ['tasks.example.org', 'https://tasks.example.org'],
    ['  Tasks.Example.ORG/  ', 'https://tasks.example.org'],
    ['HTTPS://Example.ORG', 'https://example.org'],
    ['https://tasks.example.org/some/path?x=1#y', 'https://tasks.example.org'],
    ['tasks.example.org?x=1', 'https://tasks.example.org'],
    ['http://192.168.1.20:8000', 'http://192.168.1.20:8000'],
    ['nas:8000', 'https://nas:8000'],
    ['localhost', 'https://localhost'],
    ['[::1]:8000', 'https://[::1]:8000'],
    ['[2001:DB8::1]:8443', 'https://[2001:db8::1]:8443'],
    ['[::ffff:192.0.2.1]', 'https://[::ffff:192.0.2.1]'],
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
    'user@example.org',
    'example..org',
    '.example.org',
    '-example.org',
    'example.org.',
    'example.org:0',
    'example.org:99999',
    'http//example.org',
    'https//tasks.example.org',
    'http:example.org',
    'http:8000',
    'https:/example.org',
    '[:]',
    '[.]',
    '[1::2::3]',
    '[1:2:3:4:5:6:7:8:9]',
    '999.999.999.999',
    '1.2.3',
    '010.0.0.1',
  ])('rejects %j', (input) => {
    expect(() => normalizeServerUrl(input)).toThrow(InvalidServerUrlError);
  });

  it('normalizes the default server as a user might type it', () => {
    const typed = `${DEFAULT_SERVER_URL.replace('https://', '').toUpperCase()}/`;
    expect(normalizeServerUrl(typed)).toBe(DEFAULT_SERVER_URL);
  });
});

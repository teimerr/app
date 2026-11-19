import { expect, it } from 'vitest';

import { decodeQuery, encodeQuery } from './query-string';

it('encodes parameters and leaves out undefined ones', () => {
  expect(encodeQuery({ a: '1', b: 'x y&z', c: undefined })).toBe('a=1&b=x%20y%26z');
});

it('reads the query of a URL, ignoring its fragment', () => {
  expect(decodeQuery('teimerr://auth?code=a%2Bb&state=s+t&iss=https%3A%2F%2Fx#frag')).toEqual({
    code: 'a+b',
    state: 's t',
    iss: 'https://x',
  });
});

it('keeps the first of repeated names and skips malformed parts', () => {
  expect(decodeQuery('?a=1&a=2&b=%E0%A4%A&c=3=4&&d')).toEqual({ a: '1', c: '3=4', d: '' });
});

it('reads a bare query string', () => {
  expect(decodeQuery('code=ABC')).toEqual({ code: 'ABC' });
});

it('round-trips', () => {
  const params = { error_description: 'Saved, but not signed in.', state: 'é/?' };
  expect(decodeQuery(encodeQuery(params))).toEqual(params);
});

import { expect, it } from 'vitest';

import { readTokenAnswer } from './token-response';

it('reads tokens', () => {
  const body = { access_token: 'a', expires_in: 900, refresh_token: 'r', token_type: 'Bearer' };

  expect(readTokenAnswer(200, body)).toEqual({ kind: 'tokens', body });
});

it("reads the server's refusal, which ends a session", () => {
  expect(readTokenAnswer(400, { error: 'invalid_grant', error_description: 'Spent.' })).toEqual({
    kind: 'refused',
    error: 'invalid_grant',
    description: 'Spent.',
  });
});

it.each([
  ['a captive portal', 200, null],
  ['a proxy page', 403, null],
  ['a JSON 404 from something else', 404, { error: 'not_found' }],
  ['rate limiting', 429, { error: 'temporarily_unavailable' }],
  ['a server error', 503, { detail: 'down' }],
  ['a 400 page that is no OAuth error', 400, { message: 'Bad request' }],
])('treats %s as unavailable, not as a signed-out session', (_case, status, body) => {
  expect(readTokenAnswer(status, body)).toEqual({ kind: 'unavailable' });
});

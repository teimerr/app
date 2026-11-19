import { expect, expectTypeOf, it } from 'vitest';

import { createApiClient, type Problem, type ServerInfo } from './index';

it('calls the server with the generated types', async () => {
  const requests: string[] = [];
  const client = createApiClient({
    baseUrl: 'https://example.org',
    fetch: (input) => {
      requests.push(input instanceof Request ? input.url : String(input));
      return Promise.resolve(Response.json({ status: 'ok' }));
    },
  });

  const { data, error } = await client.GET('/healthz');

  expect(error).toBeUndefined();
  expect(data).toEqual({ status: 'ok' });
  expect(requests).toEqual(['https://example.org/healthz']);
});

it('types server-info, which the app reads before anything else', async () => {
  const serverInfo = {
    version: '0.2.0',
    api_versions: ['v1'],
    features: [],
    min_app_version: '0.0.0',
    app_error_reporting: null,
    login_methods: ['google'],
    signup_mode: 'invite',
  } satisfies ServerInfo;
  const client = createApiClient({
    baseUrl: 'https://example.org',
    fetch: () => Promise.resolve(Response.json(serverInfo)),
  });

  const { data } = await client.GET('/api/server-info');

  expect(data?.api_versions).toEqual(['v1']);
  expect(data?.app_error_reporting).toBeNull();
  expect(data?.login_methods).toEqual(['google']);
});

it('types error responses as problems', async () => {
  const problem = {
    type: 'about:blank',
    title: 'Service Unavailable',
    status: 503,
    detail: 'The database is unreachable.',
    request_id: '01a1f083-2df1-7309-9f63-3edd1f682d38',
  } satisfies Problem;
  const client = createApiClient({
    baseUrl: 'https://example.org',
    fetch: () =>
      Promise.resolve(
        new Response(JSON.stringify(problem), {
          status: 503,
          headers: { 'content-type': 'application/problem+json' },
        }),
      ),
  });

  const { data, error } = await client.GET('/readyz');

  expect(data).toBeUndefined();
  expectTypeOf(error).toEqualTypeOf<Problem | undefined>();
  expect(error?.detail).toBe('The database is unreachable.');
  expect(error?.request_id).toBe(problem.request_id);
});

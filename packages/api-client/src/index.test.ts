import { expect, it } from 'vitest';

import { createApiClient } from './index';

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

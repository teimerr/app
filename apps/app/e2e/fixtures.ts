import { test as base, expect, type Browser, type Page } from '@playwright/test';

/**
 * Every spec imports `test` from here. It fails the test when the page logs a
 * console error or throws, so broken screens can't pass on what they happen
 * to render.
 *
 * A test that provokes an error response on purpose (a wrong setup code, a
 * signed-out device's 401) names it in `allowedBrowserErrors`: browsers log
 * every failed request as a console error.
 */
export const test = base.extend<{ browserErrors: string[]; allowedBrowserErrors: RegExp[] }>({
  allowedBrowserErrors: [[], { option: true }],
  // Each test is a network of its own to the server's per-address rate limits.
  extraHTTPHeaders: async ({}, provide) => {
    await provide(clientAddress());
  },
  browserErrors: [
    async ({ page, allowedBrowserErrors }, use) => {
      const errors: string[] = [];
      page.on('console', (message) => {
        const text = message.text();
        if (message.type() === 'error' && !allowedBrowserErrors.some((allowed) => allowed.test(text))) {
          errors.push(`console.error: ${text}`);
        }
      });
      page.on('pageerror', (error) => errors.push(`uncaught: ${error.message}`));
      await use(errors);
      expect(errors, 'browser errors during the test').toEqual([]);
    },
    { auto: true },
  ],
});

export { expect };

/** A failed request with this status, as Chrome logs it. */
export function failedRequest(status: number): RegExp {
  return new RegExp(`^Failed to load resource: the server responded with a status of ${status} `);
}

/**
 * A client address of its own, as the server's proxy would report it. The e2e
 * server trusts X-Forwarded-For from localhost, like a server behind Caddy,
 * so tests don't share the per-address limits on signing in.
 */
function clientAddress(): Record<string, string> {
  const octet = () => Math.floor(Math.random() * 254) + 1;
  return { 'X-Forwarded-For': `10.${octet()}.${octet()}.${octet()}` };
}

/** Another device: a browser context of its own, on a network of its own. */
export function anotherDevice(browser: Browser): Promise<Page> {
  return browser.newPage({ extraHTTPHeaders: clientAddress() });
}

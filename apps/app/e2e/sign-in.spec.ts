import { expect, test } from './fixtures';
import { chooseGoogleAccount, newAccount, signUp } from './helpers';

test('the app opens on sign-in, with the methods this server offers', async ({ page }) => {
  await page.goto('/');

  await expect(page).toHaveURL('/sign-in');
  await expect(page.getByRole('heading', { level: 1, name: 'Sign in to Teimerr' })).toBeVisible();
  const google = page.getByRole('button', { name: 'Sign in with Google' });
  await expect(google).toBeVisible();
  await expect(google).toHaveCSS('width', '198px');
  const artwork = google.locator('img');
  await expect(artwork).toHaveAttribute('src', /^data:image\/png;base64,/);
  await expect(artwork).toHaveJSProperty('naturalWidth', 540);
  const server = page.getByRole('button', { name: /^Change server/ });
  await expect(server.getByText('localhost:8082', { exact: true })).toBeVisible();
});

test.describe('mouse interaction', () => {
  test.use({ colorScheme: 'dark', hasTouch: false });

  test('the Google sign-in artwork responds to hover and press', async ({ page }) => {
    await page.goto('/sign-in');
    const google = page.getByRole('button', { name: 'Sign in with Google' });
    await expect(google.locator('img')).toHaveJSProperty('naturalWidth', 540);
    const resting = await google.screenshot();
    await google.hover();
    const hovered = await google.screenshot();
    expect(hovered).not.toEqual(resting);
    await page.mouse.down();
    expect(await google.screenshot()).not.toEqual(hovered);
    await page.mouse.move(0, 0);
    await page.mouse.up();
  });
});

test('sign-in is centered in the viewport', async ({ page }) => {
  await page.goto('/sign-in');
  const screen = page.getByRole('main', { name: 'Sign in to Teimerr' });
  await expect(screen.getByRole('heading')).toHaveCSS('text-align', 'center');
  await expect.poll(() => screen.evaluate((element) => {
    const bounds = element.getBoundingClientRect();
    return Math.abs(bounds.top + bounds.height / 2 - innerHeight / 2);
  })).toBeLessThan(3);
});

test('the Google sign-in spinner replaces the artwork at full opacity', async ({ page }) => {
  await page.goto('/sign-in');
  const google = page.getByRole('button', { name: 'Sign in with Google' });
  await expect(google).toBeEnabled();

  // Expire the cached server info and hold its recheck before the tab leaves.
  await page.clock.setFixedTime(Date.now() + 10 * 60_000);
  let sendServerInfo: () => void = () => undefined;
  const waiting = new Promise<void>((resolve) => { sendServerInfo = resolve; });
  await page.route('**/api/server-info', async (route) => {
    await waiting;
    await route.continue();
  }, { times: 1 });

  try {
    await google.click();
    await expect(google.getByLabel('Signing in…')).toBeVisible();
    await expect(google).toBeDisabled();
    await expect(google).toHaveCSS('opacity', '1');
    await expect(google.locator('img')).toHaveCount(0);
  } finally {
    sendServerInfo();
  }
  await expect(page.getByRole('heading', { name: 'Choose a test account' })).toBeVisible();
});

test.describe('offline sign-in', () => {
  test.use({ allowedBrowserErrors: [/net::ERR_INTERNET_DISCONNECTED/] });

  test('a failed server check lets the user switch servers', async ({ page, context }) => {
    await page.goto('/sign-in');
    const google = page.getByRole('button', { name: 'Sign in with Google' });
    await expect(google).toBeEnabled();
    await page.clock.setFixedTime(Date.now() + 10 * 60_000);
    await context.setOffline(true);

    await google.click();

    await expect(page.getByRole('alert')).toHaveText(/No Teimerr server answered/);
    await page.getByRole('button', { name: /^Change server/ }).click();
    await expect(page.getByRole('heading', { name: 'Connect to a different server' })).toBeVisible();
    await page.getByRole('button', { name: 'Back to sign in' }).click();
    await context.setOffline(false);
    await expect(google).toBeEnabled();
    await expect(page.getByRole('alert')).toHaveCount(0);
  });
});

for (const { address, destination } of [
  { address: 'tasks.example.org', destination: 'https://tasks.example.org/sign-in' },
  { address: 'localhost:8084', destination: 'http://localhost:8084/sign-in' },
]) {
  test(`opens the sign-in page on ${address}`, async ({ page }) => {
    await page.route(destination, (route) =>
      route.fulfill({ contentType: 'text/html', body: '<h1>Server sign-in</h1>' }),
    );
    await page.goto('/sign-in');
    await page.getByRole('button', { name: /^Change server/ }).click();
    await expect(page.getByRole('heading', { name: 'Connect to a different server' })).toBeVisible();
    const field = page.getByRole('textbox', { name: 'Server address' });
    await field.fill('file:///tmp');
    await field.press('Enter');
    await expect(page.getByRole('alert')).toHaveText(/enter a server address/i);
    await field.fill(address);
    await page.getByRole('button', { name: 'Connect', exact: true }).click();
    await expect(page).toHaveURL(destination);
    await expect(page.getByRole('heading', { name: 'Server sign-in' })).toBeVisible();
  });
}

test('someone with an account signs in and stays signed in across a reload', async ({ page }) => {
  const account = await signUp(page);
  await page.getByRole('link', { name: 'Account' }).click();
  await page.getByRole('button', { name: 'Sign out', exact: true }).click();
  await expect(page).toHaveURL('/sign-in');

  let exchangeCode: () => void = () => undefined;
  const waiting = new Promise<void>((resolve) => { exchangeCode = resolve; });
  await page.route('**/oauth/token', async (route) => {
    await waiting;
    await route.continue();
  }, { times: 1 });

  await page.getByRole('button', { name: 'Sign in with Google' }).click();
  try {
    await Promise.all([page.waitForRequest('**/oauth/token'), chooseGoogleAccount(page, account)]);
    await expect(page).toHaveURL(/\/auth\?/);
    await expect(page.getByRole('main')).toHaveCount(0);
    await expect(page.getByLabel('Signing in…')).toHaveCount(0);
  } finally {
    exchangeCode();
  }
  await expect(page.getByRole('heading', { level: 1, name: 'Tasks' })).toBeVisible();
  await page.reload();

  await expect(page.getByRole('heading', { level: 1, name: 'Tasks' })).toBeVisible();
});

test('submitting a new account with Enter shows that the server is invite-only', async ({ page }) => {
  await page.goto('/sign-in');
  await page.getByRole('button', { name: 'Sign in with Google' }).click();
  const account = page.getByRole('textbox', { name: 'Test account' });
  await account.fill(newAccount());
  await account.press('Enter');

  await expect(page).toHaveURL('/sign-in');
  await expect(page.getByRole('alert')).toHaveText(/invite-only/);
});

test('cancelling at Google comes back to sign-in', async ({ page }) => {
  await page.goto('/sign-in');
  await page.getByRole('button', { name: 'Sign in with Google' }).click();
  await expect(page.getByRole('button')).toHaveText(['Cancel', 'Continue']);
  const cancel = page.getByRole('button', { name: 'Cancel' });
  await expect(cancel).toHaveCSS('border-top-width', '0px');
  await cancel.click();

  await expect(page).toHaveURL('/sign-in');
  await expect(page.getByRole('alert')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Sign in with Google' })).toBeEnabled();
});

test("a server that isn't set up yet points to setup", async ({ page }) => {
  await page.route('**/api/server-info', async (route) => {
    const response = await route.fetch();
    await route.fulfill({ response, json: { ...(await response.json()), login_methods: [] } });
  });

  await page.goto('/sign-in');

  await expect(page.getByRole('alert')).toHaveText(/isn’t set up yet/);
  await page.getByRole('link', { name: 'Set up this server' }).click();
  await expect(page).toHaveURL('/setup');
});

test('a server that needs a newer app says so', async ({ page }) => {
  await page.route('**/api/server-info', async (route) => {
    const response = await route.fetch();
    await route.fulfill({ response, json: { ...(await response.json()), min_app_version: '99.0.0' } });
  });

  await page.goto('/sign-in');

  await expect(page.getByRole('alert')).toHaveText(/needs a newer app/);
});

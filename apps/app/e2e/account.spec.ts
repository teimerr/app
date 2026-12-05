import { anotherDevice, expect, failedRequest, test } from './fixtures';
import { chooseGoogleAccount, newAccount, signIn, signUp } from './helpers';

test('the account lists this device', async ({ page }) => {
  const account = await signUp(page);

  await page.goto('/account');

  await expect(page.getByRole('heading', { level: 1, name: 'Account' })).toBeVisible();
  await expect(page.getByRole('group', { name: 'Server' }).getByText('localhost:8082', { exact: true })).toBeVisible();
  await expect(page.getByText(`${account}@example.com · Member`, { exact: true })).toBeVisible();
  const devices = page.getByRole('list', { name: 'Signed-in devices' });
  await expect(devices.getByRole('listitem')).toHaveCount(1);
  await expect(devices.getByText('This device')).toBeVisible();
  // Room below the last actions, so they don't sit on the screen's edge.
  await expect(page.getByRole('button', { name: 'Sign out', exact: true }).locator('..'))
    .toHaveCSS('margin-bottom', '32px');
});

test('the account appears at once, when all of it has loaded', async ({ page }) => {
  await signUp(page);
  let release = () => {};
  const held = new Promise<void>((resolve) => { release = resolve; });
  await page.route('**/api/v1/me/sessions', async (route) => {
    await held;
    await route.fallback();
  });

  await page.goto('/account');

  await expect(page.getByRole('progressbar', { name: 'Loading account…' })).toBeVisible();
  await expect(page.getByRole('group', { name: 'Server' })).toHaveCount(0);
  await expect(page.getByRole('heading', { level: 2 })).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'Sign out', exact: true })).toHaveCount(0);
  release();
  await expect(page.getByRole('list', { name: 'Signed-in devices' }).getByRole('listitem')).toHaveCount(1);
  await expect(page.getByRole('group', { name: 'Server' })).toBeVisible();
  await expect(page.getByRole('heading', { level: 2, name: 'Notifications' })).toBeVisible();
  await expect(page.getByRole('progressbar')).toHaveCount(0);
});

test.describe('a server out of reach', () => {
  // The aborted requests, as the browser reports them.
  test.use({ allowedBrowserErrors: [/net::ERR_FAILED/] });

  test('doesn’t keep the account loading, so Sign out stays in reach', async ({ page }) => {
    await signUp(page);
    const outage = (route: { abort: () => Promise<void> }) => route.abort();
    await page.route('**/api/v1/me/sessions', outage);
    await page.route('**/healthz', outage);

    await page.goto('/account');

    const devices = page.getByRole('heading', { level: 2, name: 'Signed-in devices' }).locator('..');
    await expect(devices.getByRole('alert')).toHaveText(/^Can’t reach the server/);
    await expect(page.getByRole('button', { name: 'Sign out', exact: true })).toBeVisible();
    await page.unroute('**/api/v1/me/sessions', outage);
    await page.unroute('**/healthz', outage);
    await expect(page.getByRole('list', { name: 'Signed-in devices' }).getByRole('listitem')).toHaveCount(1, { timeout: 15_000 });
  });
});

test.describe('signing another device out', () => {
  // The other device's stream and refresh are refused once it is signed out.
  test.use({ allowedBrowserErrors: [failedRequest(400), failedRequest(401)] });

  test('ends that device’s session at once', async ({ page, browser }) => {
    const account = await signUp(page);
    const phone = await anotherDevice(browser);
    await signIn(phone, account);
    await page.goto('/account');

    const devices = page.getByRole('list', { name: 'Signed-in devices' });
    await expect(devices.getByRole('listitem')).toHaveCount(2);
    await devices.getByRole('button', { name: /^Sign out / }).click();

    await expect(devices.getByRole('listitem')).toHaveCount(1);
    await expect(phone.getByRole('heading', { level: 1, name: 'Sign in to Teimerr' })).toBeVisible();
    await expect(phone.getByRole('alert')).toHaveText('You were signed out.');
    await phone.close();
  });
});

test.describe('a test notification', () => {
  test.use({ allowedBrowserErrors: [failedRequest(409)] });

  test('without a phone, says no device has notifications on', async ({ page }) => {
    await signUp(page);
    await page.goto('/account');

    await page.getByRole('button', { name: 'Send a test notification' }).click();

    await expect(page.getByRole('alert')).toHaveText('No device of this account has notifications on.');
  });
});

test('deleting the account removes it, after a confirmation', async ({ page }) => {
  const account = await signUp(page);
  await page.goto('/account');

  const trigger = page.getByRole('main').getByRole('button', { name: 'Delete account', exact: true });
  const red = await trigger.getByText('Delete account', { exact: true })
    .evaluate((label) => getComputedStyle(label).color);
  await trigger.click();
  const dialog = page.getByRole('alertdialog', { name: 'Delete your account?' });
  const cancel = dialog.getByRole('button', { name: 'Cancel' });
  const confirm = dialog.getByRole('button', { name: 'Delete account', exact: true });
  await expect(confirm.getByText('Delete account', { exact: true })).toHaveCSS('color', red);
  await expect(confirm.locator('..')).toHaveCSS('justify-content', 'center');
  await cancel.click();
  await expect(page.getByRole('heading', { level: 1, name: 'Account' })).toBeVisible();
  await trigger.click();
  await confirm.click();
  await expect(page.getByRole('heading', { level: 1, name: 'Sign in to Teimerr' })).toBeVisible();

  // The same Google account is a stranger now, and this server is invite-only.
  await page.getByRole('button', { name: 'Sign in with Google' }).click();
  await chooseGoogleAccount(page, account);
  await expect(page.getByRole('alert')).toHaveText(/invite-only/);
});

test.describe('signing out after a reload', () => {
  // The spent refresh cookie, replayed below, is refused.
  test.use({ allowedBrowserErrors: [failedRequest(400)] });

  test('ends the session on the server, not only in the tab', async ({ page, context }) => {
    await signUp(page);
    await page.reload();
    const cookie = (await context.cookies()).find((each) => each.name === 'teimerr_refresh');
    expect(cookie).toBeDefined();

    await page.getByRole('link', { name: 'Account' }).click();
    await page.getByRole('button', { name: 'Sign out', exact: true }).click();
    await expect(page.getByRole('heading', { level: 1, name: 'Sign in to Teimerr' })).toBeVisible();

    const replay = await page.request.post('/oauth/token', {
      form: { grant_type: 'refresh_token', client_id: 'teimerr-web' },
      headers: { Cookie: `teimerr_refresh=${cookie?.value ?? ''}` },
    });
    expect(replay.status()).toBe(400);
    expect(((await replay.json()) as { error: string }).error).toBe('invalid_grant');
  });
});

test('switching accounts signs out the other tab in the same browser', async ({ page, context }) => {
  const first = await signUp(page);
  const other = await context.newPage();
  await other.goto('/');
  await other.getByRole('link', { name: 'Account' }).click();
  await expect(other.getByText(`${first}@example.com`, { exact: false })).toBeVisible();

  const second = await signUp(page, newAccount());
  await page.getByRole('link', { name: 'Account' }).click();
  await expect(page.getByText(`${second}@example.com`, { exact: false })).toBeVisible();
  await expect(other.getByRole('heading', { name: 'Sign in to Teimerr' })).toBeVisible();
});

import { anotherDevice, expect, failedRequest, test } from './fixtures';
import { chooseGoogleAccount, newAccount, newInvite } from './helpers';

test('an invite link lets one new person create an account', async ({ page, browser }) => {
  const { code } = await newInvite(page.request);

  await page.goto(`/invite?code=${code}`);
  await expect(page.getByRole('heading', { level: 1, name: 'You’re invited to Teimerr' })).toBeVisible();
  await page.getByRole('button', { name: 'Sign in with Google' }).click();
  await chooseGoogleAccount(page, newAccount());
  await expect(page.getByRole('heading', { level: 1, name: 'Tasks' })).toBeVisible();

  // The same link, for a second person, in a browser of their own.
  const other = await anotherDevice(browser);
  await other.goto(`/invite?code=${code}`);
  await other.getByRole('button', { name: 'Sign in with Google' }).click();
  await chooseGoogleAccount(other, newAccount());
  await expect(other).toHaveURL(new RegExp(`/invite\\?code=${code}$`));
  await expect(other.getByRole('alert')).toHaveText(/has been used, has expired, or was revoked/);
  await other.close();
});

test('the invite stays in the browser', async ({ page }) => {
  const { code } = await newInvite(page.request);

  await page.goto(`/invite?code=${code}`);

  await expect(page.getByRole('button', { name: 'Sign in with Google' })).toBeVisible();
  await expect(page.locator('a[href^="teimerr:"]')).toHaveCount(0);
});

test('an expired sign-in returns to the original invite', async ({ page }) => {
  const { code } = await newInvite(page.request);
  await page.goto(`/invite?code=${code}`);
  const google = page.getByRole('button', { name: 'Sign in with Google' });
  await google.click();
  await expect(page.getByRole('heading', { name: 'Choose a test account' })).toBeVisible();
  await page.context().clearCookies({ name: 'teimerr_flow' });
  await page.getByRole('button', { name: 'Cancel' }).click();

  await expect(page).toHaveURL(`/invite?code=${code}`);
  await expect(page.getByRole('alert')).toHaveText(/expired or was started in another tab/);
  await expect(google).toBeEnabled();
});

test('an invite link without its code says so', async ({ page }) => {
  await page.goto('/invite');

  await expect(page.getByRole('alert')).toHaveText(/incomplete/);
});

test.describe('without a server answer', () => {
  test.use({ allowedBrowserErrors: [failedRequest(503)] });

  test('a server that is down says so on the invite', async ({ page }) => {
    await page.route('**/api/server-info', (route) => route.fulfill({ status: 503 }));

    await page.goto('/invite?code=abc');

    await expect(page.getByRole('alert')).toHaveText(/isn’t working right now/);
  });
});

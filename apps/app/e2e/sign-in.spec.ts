import { expect, test } from './fixtures';
import { chooseGoogleAccount, newAccount, signUp } from './helpers';

test('the app opens on sign-in, with the methods this server offers', async ({ page }) => {
  await page.goto('/');

  await expect(page).toHaveURL('/sign-in');
  await expect(page.getByRole('heading', { level: 1, name: 'Sign in to Teimerr' })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Continue with Google' })).toBeVisible();
  // The web app belongs to its server: no other servers to choose.
  await expect(page.getByText('Use a self-hosted server')).toHaveCount(0);
});

test('someone with an account signs in and stays signed in across a reload', async ({ page }) => {
  const account = await signUp(page);
  await page.getByRole('link', { name: 'Account' }).click();
  await page.getByRole('button', { name: 'Sign out', exact: true }).click();
  await expect(page).toHaveURL('/sign-in');

  await page.getByRole('button', { name: 'Continue with Google' }).click();
  await chooseGoogleAccount(page, account);
  await expect(page.getByRole('heading', { level: 1, name: 'Tasks' })).toBeVisible();
  await page.reload();

  await expect(page.getByRole('heading', { level: 1, name: 'Tasks' })).toBeVisible();
});

test('a new person without an invite is told the server is invite-only', async ({ page }) => {
  await page.goto('/sign-in');
  await page.getByRole('button', { name: 'Continue with Google' }).click();
  await chooseGoogleAccount(page, newAccount());

  await expect(page).toHaveURL('/sign-in');
  await expect(page.getByRole('alert')).toHaveText(/invite-only/);
});

test('cancelling at Google comes back to sign-in', async ({ page }) => {
  await page.goto('/sign-in');
  await page.getByRole('button', { name: 'Continue with Google' }).click();
  await page.getByRole('button', { name: 'Cancel' }).click();

  await expect(page).toHaveURL('/sign-in');
  await expect(page.getByRole('alert')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Continue with Google' })).toBeEnabled();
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

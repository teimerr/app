import { expect, failedRequest, test } from './fixtures';
import { chooseGoogleAccount, newAccount, newSetupCode } from './helpers';

// The e2e server's fake Google accepts this client (FakeGoogle in support.py).
const CLIENT_ID = 'fake-client.apps.googleusercontent.com';
const CLIENT_SECRET = 'fake-client-secret';

test('setup saves a provider only after a test sign-in, then signs its admin in', async ({ page, request }) => {
  const code = await newSetupCode(request);
  await page.goto('/setup');

  await page.getByLabel('Setup code').fill(code);
  await page.getByRole('button', { name: 'Check code' }).click();
  await expect(page.getByText('http://localhost:8082/oauth/callback/google')).toBeVisible();
  await page.getByLabel('Client ID').fill(CLIENT_ID);
  await page.getByLabel('Client secret').fill('a typo');
  await page.getByRole('button', { name: 'Sign in with Google to test it' }).click();
  const admin = newAccount();
  await chooseGoogleAccount(page, admin);

  await expect(page).toHaveURL('/setup');
  await expect(page.getByRole('alert')).toHaveText(/didn't work, so nothing was saved/);
  await expect(page.getByLabel('Client ID')).toHaveValue(CLIENT_ID);
  await page.getByLabel('Client secret').fill(CLIENT_SECRET);
  await page.getByRole('button', { name: 'Sign in with Google to test it' }).click();
  await chooseGoogleAccount(page, admin);

  await expect(page.getByRole('heading', { level: 1, name: 'Tasks' })).toBeVisible();
  await page.goto('/account');
  await expect(page.getByText(/· admin$/)).toBeVisible();
});

test('an admin invites someone and opens setup to change the provider', async ({ page, request }) => {
  const code = await newSetupCode(request);
  await page.goto(`/setup?code=${code}`);
  // The code is taken out of the address so it doesn't stay in the history.
  await expect(page).toHaveURL('/setup');
  await expect(page.getByLabel('Setup code')).toHaveValue(code);
  await page.getByRole('button', { name: 'Check code' }).click();
  await page.getByLabel('Client ID').fill(CLIENT_ID);
  await page.getByLabel('Client secret').fill(CLIENT_SECRET);
  await page.getByRole('button', { name: 'Sign in with Google to test it' }).click();
  await chooseGoogleAccount(page, newAccount());
  await expect(page.getByRole('heading', { level: 1, name: 'Tasks' })).toBeVisible();

  await page.goto('/account');
  // Invites belong to the server, so other tests' invites show here too.
  const invitee = `${newAccount()}@example.com`;
  await page.getByLabel('Email (optional)').fill(invitee);
  await page.getByRole('button', { name: 'Create invite link' }).click();
  await expect(page.getByLabel('Invite link')).toHaveText(/^http:\/\/localhost:8082\/invite\?code=/);
  const invite = page.getByRole('list', { name: 'Open invites' }).getByRole('listitem').filter({ hasText: invitee });
  await expect(invite).toHaveCount(1);
  await invite.getByRole('button', { name: /^Revoke/ }).click();
  await expect(invite).toHaveCount(0);

  await page.getByRole('button', { name: 'Change login provider' }).click();
  await expect(page).toHaveURL('/setup');
  await page.getByRole('button', { name: 'Check code' }).click();
  await expect(page.getByText(/nobody’s account changes/)).toBeVisible();
});

test.describe('a wrong setup code', () => {
  test.use({ allowedBrowserErrors: [failedRequest(404)] });

  test('is refused', async ({ page }) => {
    await page.goto('/setup');

    await page.getByLabel('Setup code').fill('WRONG-CODE0-00000-00000');
    await page.getByRole('button', { name: 'Check code' }).click();

    await expect(page.getByRole('alert')).toHaveText(/wrong, used or expired/);
  });
});

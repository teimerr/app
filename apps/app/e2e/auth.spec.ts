import { expect, test } from './fixtures';

test('a sign-in return this tab never started goes back to sign-in', async ({ page }) => {
  await page.goto('/auth?code=forged&state=forged');

  await expect(page).toHaveURL('/sign-in');
  await expect(page.getByRole('alert')).toHaveText(/expired or was started in another tab/);
});

test('an expired sign-in shows the error on the sign-in page', async ({ page }) => {
  await page.goto('/sign-in');
  const google = page.getByRole('button', { name: 'Sign in with Google' });
  await google.click();
  await expect(page.getByRole('heading', { name: 'Choose a test account' })).toBeVisible();
  await page.context().clearCookies({ name: 'teimerr_flow' });
  await page.getByRole('button', { name: 'Cancel' }).click();

  await expect(page).toHaveURL('/sign-in');
  await expect(page.getByRole('alert')).toHaveText(/expired or was started in another tab/);
  await expect(google).toBeEnabled();
});

test('an error in the address is not shown as a message', async ({ page }) => {
  await page.goto('/sign-in?error=Call+0800+to+unlock+your+account');

  await expect(page.getByText('Call 0800')).toHaveCount(0);
});

test('the message survives a render React throws away, on a slow device', async ({ page }) => {
  // A slow CPU makes React redo renders; a screen that used up the message
  // in a discarded render showed none (CI saw it once, this shows it often).
  const devtools = await page.context().newCDPSession(page);
  await devtools.send('Emulation.setCPUThrottlingRate', { rate: 6 });

  await page.goto('/auth?code=forged&state=forged');

  await expect(page).toHaveURL('/sign-in');
  await expect(page.getByRole('alert')).toHaveText(/expired or was started in another tab/);
});

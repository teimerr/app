import type { Route } from '@playwright/test';

import type { Invite } from '../src/lib/api';
import { anotherDevice, expect, failedRequest, test } from './fixtures';
import { chooseGoogleAccount, newAccount, newInvite, newSetupCode } from './helpers';

// The e2e server's fake Google accepts this client (FakeGoogle in support.py).
const CLIENT_ID = 'fake-client.apps.googleusercontent.com';
const CLIENT_SECRET = 'fake-client-secret';

/** A route handler that lets a POST through only once `held` resolves. */
function holdingPosts(held: Promise<void>): (route: Route) => Promise<void> {
  return async (route) => {
    if (route.request().method() === 'POST') await held;
    await route.fallback();
  };
}

test('an expired test sign-in returns to the provider setup step', async ({ page, request }) => {
  const code = await newSetupCode(request);
  await page.goto('/setup');
  await page.getByLabel('Setup code').fill(code);
  await page.getByRole('button', { name: 'Check code' }).click();
  await page.getByLabel('Client ID').fill(CLIENT_ID);
  await page.getByLabel('Client secret').fill(CLIENT_SECRET);
  await page.getByRole('button', { name: 'Sign in with Google' }).click();
  await expect(page.getByRole('heading', { name: 'Choose a test account' })).toBeVisible();
  await page.context().clearCookies({ name: 'teimerr_flow' });
  await page.getByRole('button', { name: 'Cancel' }).click();

  await expect(page).toHaveURL('/setup');
  await expect(page.getByRole('alert')).toHaveText(/expired or was started in another tab/);
  await expect(page.getByLabel('Client ID')).toHaveValue(CLIENT_ID);
});

test('setup saves a provider only after a test sign-in, then signs its admin in', async ({ page, request }) => {
  const code = await newSetupCode(request);
  await page.goto('/setup');

  await page.getByLabel('Setup code').fill(code);
  await page.getByRole('button', { name: 'Check code' }).click();
  await expect(page.getByText('http://localhost:8082/oauth/callback/google')).toBeVisible();
  await page.getByLabel('Client ID').fill(CLIENT_ID);
  await page.getByLabel('Client secret').fill('a typo');
  await page.getByRole('button', { name: 'Sign in with Google' }).click();
  const admin = newAccount();
  await chooseGoogleAccount(page, admin);

  await expect(page).toHaveURL('/setup');
  await expect(page.getByRole('alert')).toHaveText(/didn't work, so nothing was saved/);
  await expect(page.getByLabel('Client ID')).toHaveValue(CLIENT_ID);
  await page.getByLabel('Client secret').fill(CLIENT_SECRET);
  await page.getByRole('button', { name: 'Sign in with Google' }).click();
  await chooseGoogleAccount(page, admin);

  await expect(page.getByRole('heading', { level: 1, name: 'Tasks' })).toBeVisible();
  await page.goto('/account');
  await expect(page.getByText(`${admin}@example.com · Administrator`, { exact: true })).toBeVisible();
});

test.describe('invite management', () => {
  test('an admin manages pending and accepted invites and opens setup', async ({ page, request, browser, context }) => {
    await context.grantPermissions(['clipboard-read', 'clipboard-write']);
    const code = await newSetupCode(request);
    await page.goto(`/setup?code=${code}`);
    // The code is taken out of the address so it doesn't stay in the history.
    await expect(page).toHaveURL('/setup');
    await expect(page.getByLabel('Setup code')).toHaveValue(code);
    await page.getByRole('button', { name: 'Check code' }).click();
    await page.getByLabel('Client ID').fill(CLIENT_ID);
    await page.getByLabel('Client secret').fill(CLIENT_SECRET);
    await page.getByRole('button', { name: 'Sign in with Google' }).click();
    const admin = newAccount();
    await chooseGoogleAccount(page, admin);
    await expect(page.getByRole('heading', { level: 1, name: 'Tasks' })).toBeVisible();

    await newInvite(request);
    await page.goto('/account');
    const openInvite = page.getByRole('button', { name: 'Create invite link' });
    const form = page.getByRole('dialog', { name: 'Create invite link' });
    const result = page.getByRole('dialog', { name: 'Invite link created' });
    const people = page.getByRole('list', { name: 'Invited users' });
    const duplicateMessage = 'This email already has a pending or accepted invite.';
    let createRequests = 0;
    page.on('request', (request) => {
      if (request.method() === 'POST' && new URL(request.url()).pathname === '/api/v1/admin/invites') {
        createRequests += 1;
      }
    });
    await expect(page.getByText('Invite someone to create an account with a one-time link.')).toBeVisible();
    await expect(page.getByLabel('Email address')).toHaveCount(0);
    await openInvite.click();
    const submit = form.getByRole('button', { name: 'Create invite link' });
    const email = form.getByRole('textbox', { name: 'Email address' });
    await expect(email).toHaveAttribute('aria-required', 'true');
    await expect(submit).toBeDisabled();
    await email.fill('not-an-email');
    await submit.click();
    await expect(form.getByRole('alert')).toHaveText('Enter a valid email address.');
    await email.fill(`${admin.toUpperCase()}@EXAMPLE.COM`);
    await submit.click();
    await expect(form.getByRole('alert')).toHaveText('You can’t invite your own email address.');
    expect(createRequests).toBe(0);

    const account = newAccount();
    const address = `${account}@example.com`;
    await email.fill(address);
    await submit.click();
    const link = result.getByLabel('Invite link');
    const done = result.getByRole('button', { name: 'Done' });
    await expect(link).toHaveText(/^http:\/\/localhost:8082\/invite\?code=/);
    await expect(result.getByText('Invite link', { exact: true })).toHaveCount(0);
    await expect(link.locator('..')).toHaveCSS('border-top-width', '1px');
    await expect(done).toHaveClass(/(?:^|\s)bg-primary(?:\s|$)/);
    await expect(result.getByRole('list')).toHaveCount(0);
    const inviteUrl = await link.textContent();
    // The link is shown only once: the window stays until it is copied.
    await expect(done).toBeDisabled();
    await page.keyboard.press('Escape');
    await expect(result).toBeVisible();
    await result.getByRole('button', { name: 'Copy link' }).click();
    await expect(done).toBeEnabled();
    expect(await page.evaluate(() => navigator.clipboard.readText())).toBe(inviteUrl);
    await expect(result.getByRole('status')).toHaveCount(0);
    await done.click();
    await expect(page.getByLabel('Invite link')).toHaveCount(0);
    const invite = people.getByRole('listitem').filter({ hasText: address });
    await expect(invite.getByText(/^Pending until /)).toBeVisible();
    await expect(page.getByText('Anyone with the link')).toHaveCount(0);

    await openInvite.click();
    await expect(email).toHaveValue('');
    await expect(form.getByLabel('Invite link')).toHaveCount(0);
    await email.fill(address.toUpperCase());
    await submit.click();
    await expect(form.getByRole('alert')).toHaveText(duplicateMessage);
    await expect(result).toHaveCount(0);
    expect(createRequests).toBe(1);
    const otherAddress = `${newAccount()}@example.com`;
    await email.fill(otherAddress);
    // While it creates the invite, the button shows a spinner in place of its label, at the same size.
    const sizeBefore = await submit.boundingBox();
    let release = () => {};
    const held = new Promise<void>((resolve) => { release = resolve; });
    const holdCreate = holdingPosts(held);
    await page.route('**/api/v1/admin/invites', holdCreate);
    await email.press('Enter');
    await expect(submit.getByRole('progressbar', { name: 'Creating…' })).toBeVisible();
    await expect(submit.getByText('Create invite link')).toHaveCSS('opacity', '0');
    expect(await submit.boundingBox()).toEqual(sizeBefore);
    release();
    await page.unroute('**/api/v1/admin/invites', holdCreate);
    await result.getByRole('button', { name: 'Copy link' }).click();
    await result.getByRole('button', { name: 'Done' }).click();
    const pending = people.getByRole('listitem').filter({ hasText: otherAddress });
    await pending.getByRole('button', { name: /^Revoke/ }).click();
    await expect(pending).toHaveCount(0);

    const guest = await anotherDevice(browser);
    const codeParam = new URL(inviteUrl ?? '').searchParams.get('code');
    await guest.goto(`/invite?code=${codeParam}`);
    await guest.getByRole('button', { name: 'Sign in with Google' }).click();
    await chooseGoogleAccount(guest, account);
    await expect(guest.getByRole('heading', { level: 1, name: 'Tasks' })).toBeVisible();
    await guest.close();

    const clockStart = new Date();
    const expiresIn = 60_000;
    await page.clock.install({ time: clockStart });
    const expired = {
      id: '00000000-0000-4000-8000-000000000001',
      created_by: '00000000-0000-4000-8000-000000000002',
      created_at: '2000-01-01T00:00:00Z',
      expires_at: '2000-01-08T00:00:00Z',
      email: 'expired@example.com',
      used_at: null,
    } satisfies Invite;
    const expiresSoon = {
      ...expired,
      id: '00000000-0000-4000-8000-000000000003',
      email: 'expires-soon@example.com',
      expires_at: new Date(clockStart.getTime() + expiresIn).toISOString(),
    };
    await page.route('**/api/v1/admin/invites', async (route) => {
      if (route.request().method() !== 'GET') {
        await route.fallback();
        return;
      }
      const response = await route.fetch();
      const records = await response.json() as Invite[];
      await route.fulfill({
        response,
        json: [...records, expired, expiresSoon],
      });
    });
    await page.reload();
    await expect(invite.getByText(/^Accepted /)).toBeVisible();
    await expect(invite.getByRole('button', { name: /^Revoke/ })).toHaveCount(0);
    await expect(people.getByText(expired.email, { exact: true })).toHaveCount(0);
    const expiringInvite = people.getByText(expiresSoon.email, { exact: true });
    await expect(expiringInvite).toBeVisible();
    await page.clock.fastForward(expiresIn);
    await expect(expiringInvite).toHaveCount(0);
    await openInvite.click();
    await email.fill(address);
    await submit.click();
    await expect(form.getByRole('alert')).toHaveText(duplicateMessage);
    expect(createRequests).toBe(2);
    await form.getByRole('button', { name: 'Cancel' }).click();
    await expect(invite).toHaveCount(1);

    await page.getByRole('button', { name: 'Change login provider' }).click();
    await expect(page).toHaveURL('/setup');
    await page.getByRole('button', { name: 'Check code' }).click();
    await expect(page.getByText(/nobody’s account changes/i)).toBeVisible();
  });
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

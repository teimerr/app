import { randomUUID } from 'node:crypto';

import type { APIRequestContext, Page } from '@playwright/test';

import { expect } from './fixtures';

/**
 * The e2e server (apps/server/tests/e2e_server.py) stands in for Google with a
 * page that asks which account signs in, and hands out setup codes and invite
 * links under /__e2e/. Each test signs in as people of its own, so tests run
 * in parallel against one server.
 */

/** A Google account no other test uses. */
export function newAccount(): string {
  return `e2e-${randomUUID()}`;
}

/** Sign in at the fake Google's account chooser, as Google's own page would. */
export async function chooseGoogleAccount(page: Page, account: string): Promise<void> {
  await expect(page.getByRole('heading', { name: 'Choose a test account' })).toBeVisible();
  await page.getByLabel('Test account').fill(account);
  await page.getByRole('button', { name: 'Continue' }).click();
}

export async function newInvite(request: APIRequestContext): Promise<{ code: string; url: string }> {
  const response = await request.post('/__e2e/invite');
  expect(response.ok()).toBe(true);
  return (await response.json()) as { code: string; url: string };
}

export async function newSetupCode(request: APIRequestContext): Promise<string> {
  const response = await request.post('/__e2e/setup-code');
  expect(response.ok()).toBe(true);
  return ((await response.json()) as { code: string }).code;
}

/** A new person signs up with an invite and lands on their tasks. */
export async function signUp(page: Page, account = newAccount()): Promise<string> {
  const { code } = await newInvite(page.request);
  await page.goto(`/invite?code=${code}`);
  await page.getByRole('button', { name: 'Sign in with Google' }).click();
  await chooseGoogleAccount(page, account);
  await expect(page.getByRole('heading', { level: 1, name: 'Tasks' })).toBeVisible();
  return account;
}

/** Someone with an account signs in again from the sign-in screen. */
export async function signIn(page: Page, account: string): Promise<void> {
  await page.goto('/sign-in');
  await page.getByRole('button', { name: 'Sign in with Google' }).click();
  await chooseGoogleAccount(page, account);
  await expect(page.getByRole('heading', { level: 1, name: 'Tasks' })).toBeVisible();
}

/** The app's requests that change tasks: an add, or a status change of one task. */
export const TASK_CHANGES = /\/api\/v1\/tasks(\/[^/?]+)?(\?.*)?$/;

/**
 * Resolves when the server has saved the next task change of this kind. The
 * screen shows a change before it is sent and marks nothing while it is on its
 * way, so a test that needs the server to have it waits for the answer.
 */
export async function taskSaved(page: Page, method: 'POST' | 'PATCH', timeout?: number): Promise<void> {
  await page.waitForResponse(
    (response) =>
      response.request().method() === method && TASK_CHANGES.test(response.url()) && response.ok(),
    { timeout },
  );
}

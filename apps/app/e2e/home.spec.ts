import { DEFAULT_SERVER_URL } from '@teimerr/core';

import { expect, test } from './fixtures';

test('home screen shows the app name and the default server', async ({ page }) => {
  await page.goto('/');

  await expect(page.getByRole('heading', { level: 1, name: 'Teimerr' })).toBeVisible();
  await expect(page.getByText(`Server: ${DEFAULT_SERVER_URL}`)).toBeVisible();
});

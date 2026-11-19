import { anotherDevice, expect, test } from './fixtures';
import { signIn, signUp } from './helpers';

test('a person adds a task and completes it', async ({ page }) => {
  await signUp(page);
  await page.goto('/tasks');

  await page.getByLabel('New task').fill('Water the plants');
  await page.getByLabel('New task').press('Enter');
  const task = page.getByRole('checkbox', { name: 'Water the plants' });
  await expect(task).not.toBeChecked();
  await task.click();
  await expect(task).toBeChecked();
  await page.reload();

  await expect(page.getByRole('checkbox', { name: 'Water the plants' })).toBeChecked();
});

test('a task added on one device shows on another within two seconds', async ({ page, browser }) => {
  const account = await signUp(page);
  const other = await anotherDevice(browser);
  await signIn(other, account);

  await page.getByLabel('New task').fill('Call Ada');
  await page.getByRole('button', { name: 'Add' }).click();

  // No reload: the other device hears of it through its event stream.
  await expect(other.getByRole('checkbox', { name: 'Call Ada' })).toBeVisible({ timeout: 2_000 });
  await other.close();
});

test('changes made offline show at once and are sent once back online', async ({ page, context }) => {
  await signUp(page);
  await page.getByLabel('New task').fill('Before the tunnel');
  await page.getByLabel('New task').press('Enter');
  await expect(page.getByText('Waiting to sync')).toHaveCount(0);

  await context.setOffline(true);
  await expect(page.getByText(/You’re offline/)).toBeVisible();
  await page.getByLabel('New task').fill('In the tunnel');
  await page.getByLabel('New task').press('Enter');
  await page.getByRole('checkbox', { name: 'Before the tunnel' }).click();

  await expect(page.getByRole('checkbox', { name: 'In the tunnel' })).toBeVisible();
  await expect(page.getByRole('checkbox', { name: 'Before the tunnel' })).toBeChecked();
  await expect(page.getByText('Waiting to sync')).toHaveCount(2);

  await context.setOffline(false);
  await expect(page.getByText('Waiting to sync')).toHaveCount(0);
  await page.reload();
  await expect(page.getByRole('checkbox', { name: 'In the tunnel' })).not.toBeChecked();
  await expect(page.getByRole('checkbox', { name: 'Before the tunnel' })).toBeChecked();
});

test('people see only their own tasks', async ({ page, browser }) => {
  await signUp(page);
  await page.getByLabel('New task').fill('Private to the first person');
  await page.getByLabel('New task').press('Enter');
  await expect(page.getByText('Waiting to sync')).toHaveCount(0);

  const other = await anotherDevice(browser);
  await signUp(other);

  await expect(other.getByText('No tasks yet. Add one above.')).toBeVisible();
  await other.close();
});

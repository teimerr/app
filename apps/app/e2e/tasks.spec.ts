import { anotherDevice, expect, failedRequest, test } from './fixtures';
import { signIn, signUp, TASK_CHANGES, taskSaved } from './helpers';

test('a person adds a task and completes it', async ({ page }) => {
  await signUp(page);
  await page.goto('/tasks');

  const composer = page.getByLabel('New task');
  await expect(composer).toBeInViewport();
  const add = page.getByRole('button', { name: 'Add task' });
  await expect(add).toBeDisabled();
  const center = await add.evaluate((button) => {
    const { x, y, width, height } = button.getBoundingClientRect();
    return { x: x + width / 2, y: y + height / 2 };
  });
  await page.mouse.move(center.x, center.y);
  await expect(add).toHaveCSS('background-color', 'rgba(0, 0, 0, 0)');
  await composer.fill('Water the plants');
  await composer.press('Enter');
  const open = page.getByRole('list', { name: 'Open tasks' });
  const completed = page.getByRole('list', { name: 'Completed tasks' });
  const task = open.getByRole('checkbox', { name: 'Water the plants' });
  await expect(task).not.toBeChecked();
  await task.press('Space');

  const completedTask = completed.getByRole('checkbox', { name: 'Water the plants' });
  await expect(completedTask).toBeChecked();
  await expect(completedTask).toBeFocused();
  await expect(page.getByText('All caught up.')).toBeVisible();

  const disclosure = page.getByRole('button', { name: 'Completed 1' });
  await disclosure.click();
  await expect(disclosure).toHaveAttribute('aria-expanded', 'false');
  await expect(completed).toBeHidden();
  await disclosure.click();
  await expect(disclosure).toHaveAttribute('aria-expanded', 'true');

  await page.reload();
  await expect(completedTask).toBeChecked();
  await completedTask.click();
  await expect(task).not.toBeChecked();
  await expect(disclosure).toBeHidden();
});

test('a task added on one device shows on another within two seconds', async ({ page, browser }) => {
  const account = await signUp(page);
  const other = await anotherDevice(browser);
  await signIn(other, account);

  await page.getByLabel('New task').fill('Call Ada');
  await page.getByRole('button', { name: 'Add task' }).click();

  // No reload: the other device hears of it through its event stream.
  await expect(other.getByRole('checkbox', { name: 'Call Ada' })).toBeVisible({ timeout: 2_000 });
  await other.close();
});

test.describe('a device that goes offline', () => {
  // A refetch still on its way when the network drops, as the browser reports it.
  test.use({ allowedBrowserErrors: [/net::ERR_INTERNET_DISCONNECTED/] });

  test('changes made offline show at once and are sent once back online', async ({ page, context }) => {
    await signUp(page);
    const added = taskSaved(page, 'POST');
    await page.getByLabel('New task').fill('Before the tunnel');
    await page.getByLabel('New task').press('Enter');
    await added;

    await context.setOffline(true);
    await expect(page.getByText(/You’re offline/)).toBeVisible();
    await page.getByLabel('New task').fill('In the tunnel');
    await page.getByLabel('New task').press('Enter');
    await page.getByRole('checkbox', { name: 'Before the tunnel' }).click();

    await expect(page.getByRole('checkbox', { name: 'In the tunnel' })).toBeVisible();
    await expect(page.getByRole('checkbox', { name: 'Before the tunnel' })).toBeChecked();

    const sent = Promise.all([taskSaved(page, 'POST'), taskSaved(page, 'PATCH')]);
    await context.setOffline(false);
    await sent;
    await page.reload();
    await expect(page.getByRole('checkbox', { name: 'In the tunnel' })).not.toBeChecked();
    await expect(page.getByRole('checkbox', { name: 'Before the tunnel' })).toBeChecked();
  });
});

test('people see only their own tasks', async ({ page, browser }) => {
  await signUp(page);
  const added = taskSaved(page, 'POST');
  await page.getByLabel('New task').fill('Private to the first person');
  await page.getByLabel('New task').press('Enter');
  await added;

  const other = await anotherDevice(browser);
  await signUp(other);

  await expect(other.getByText('Add your first task below.')).toBeVisible();
  await other.close();
});

test.describe('a server that is out of reach while the browser is online', () => {
  // The aborted requests, as the browser reports them.
  test.use({ allowedBrowserErrors: [/net::ERR_FAILED/] });

  test('keeps the change until the server answers again', async ({ page }) => {
    await signUp(page);
    const outage = (route: { abort: () => Promise<void> }) => route.abort();
    await page.route('**/api/v1/tasks', outage);
    await page.route('**/healthz', outage);

    await page.getByLabel('New task').fill('Sent after the outage');
    await page.getByLabel('New task').press('Enter');
    await expect(page.getByText(/server can’t be reached/)).toBeVisible();
    await expect(page.getByRole('checkbox', { name: 'Sent after the outage' })).toBeVisible();

    // The app asks the server's health check until it answers, then sends.
    const sent = taskSaved(page, 'POST', 15_000);
    await page.unroute('**/api/v1/tasks', outage);
    await page.unroute('**/healthz', outage);
    await sent;
    await page.reload();
    await expect(page.getByRole('checkbox', { name: 'Sent after the outage' })).toBeVisible();
  });
});

test('a change still waiting its turn survives a reload', async ({ page }) => {
  await signUp(page);
  // Hold each create a moment, so the completion below queues behind it.
  await page.route('**/api/v1/tasks', async (route) => {
    if (route.request().method() === 'POST') await new Promise((resolve) => setTimeout(resolve, 1_500));
    await route.continue().catch(() => undefined); // the reload may have cancelled it
  });

  await page.getByLabel('New task').fill('Done before the reload');
  await page.getByLabel('New task').press('Enter');
  await page.getByRole('checkbox', { name: 'Done before the reload' }).click();
  const completed = taskSaved(page, 'PATCH', 10_000);
  await page.reload();

  await completed;
  await page.unrouteAll({ behavior: 'ignoreErrors' });
  await page.reload();
  await expect(page.getByRole('checkbox', { name: 'Done before the reload' })).toBeChecked();
});

test.describe('a change the server refuses', () => {
  test.use({ allowedBrowserErrors: [failedRequest(422)] });

  test('shows at once, then is undone and reported', async ({ page }) => {
    await signUp(page);
    const added = taskSaved(page, 'POST');
    await page.getByLabel('New task').fill('Pay the rent');
    await page.getByLabel('New task').press('Enter');
    await added;

    // Hold each change until the test has seen it on screen, then refuse it.
    let refuse = () => {};
    const refused = new Promise<void>((resolve) => {
      refuse = resolve;
    });
    await page.route(TASK_CHANGES, async (route) => {
      if (route.request().method() === 'GET') return route.continue();
      await refused;
      await route.fulfill({
        status: 422,
        contentType: 'application/problem+json',
        body: JSON.stringify({ type: 'about:blank', title: 'Refused', status: 422, detail: 'Refused for the test.' }),
      });
    });

    const rent = page.getByRole('checkbox', { name: 'Pay the rent' });
    const plants = page.getByRole('checkbox', { name: 'Water the plants' });
    await rent.click();
    await page.getByLabel('New task').fill('Water the plants');
    await page.getByLabel('New task').press('Enter');
    await expect(rent).toBeChecked();
    await expect(plants).not.toBeChecked();

    refuse();
    await expect(rent).not.toBeChecked();
    await expect(plants).toHaveCount(0);
    await expect(page.getByText('A change wasn’t saved: Refused for the test.')).toBeVisible();
  });
});

import { expect, test } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';

test('inspect opens accessible dialogs and restores focus when closed', async ({ page }) => {
  for (const [view, label] of [
    ['cases', 'Test case details'],
    ['executions', 'Execution details'],
  ]) {
    await page.goto(`/uat/${view}`);
    const inspect = page.getByRole('button', { name: 'Inspect', exact: true }).first();
    await inspect.click();
    const details = page.getByRole('dialog', { name: label, exact: true });
    await expect(details).toBeVisible();
    await expect(details.getByRole('heading').first()).toBeInViewport();
    await page.keyboard.press('Shift+Tab');
    expect(await details.evaluate((dialog) => dialog.contains(document.activeElement))).toBe(true);
    expect(
      (await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa']).analyze()).violations,
    ).toEqual([]);
    await page.keyboard.press('Escape');
    await expect(details).toHaveCount(0);
    await expect(inspect).toBeFocused();
    expect(new URL(page.url()).searchParams.has(view === 'cases' ? 'case' : 'run')).toBe(false);
  }
});

test('requirements can be created and edited without changing their identifier', async ({
  page,
  request,
}) => {
  const id = `REQ-UI-${Date.now()}`;
  await page.goto('/uat/requirements');
  await page.getByRole('button', { name: 'New requirement', exact: true }).click();
  await page.getByLabel('Requirement id', { exact: true }).fill(id);
  await page.getByLabel('Requirement title', { exact: true }).fill('SIMULATED UI requirement');
  await page
    .getByLabel('Requirement description', { exact: true })
    .fill('Small deterministic order check');
  await page
    .getByLabel('Requirement acceptance criteria', { exact: true })
    .fill('Ten units at fifty total five hundred');
  await page.getByRole('button', { name: 'Save requirement', exact: true }).click();
  await expect(
    page.getByText(
      'Requirement saved. Existing executions retain their original requirement snapshot.',
    ),
  ).toBeVisible();
  await page.getByLabel('Search UAT records').fill(id);
  await page.getByRole('button', { name: 'Edit', exact: true }).click();
  await expect(page.getByRole('dialog', { name: 'Edit requirement', exact: true })).toBeVisible();
  await page
    .getByLabel('Requirement title', { exact: true })
    .fill('SIMULATED edited UI requirement');
  const saved = page.waitForResponse(
    (r) => r.url().endsWith(`/uat/requirements/${id}`) && r.request().method() === 'PUT',
  );
  await page.getByRole('button', { name: 'Save requirement', exact: true }).click();
  expect((await saved).status()).toBe(200);
  const actual = await (await request.get(`/api/v1/uat/requirements?q=${id}`)).json();
  expect(actual.items[0].title).toBe('SIMULATED edited UI requirement');
});

test('users configure a copied case, execute it and inspect a genuine failed SQL assertion', async ({
  page,
  request,
}) => {
  test.setTimeout(60000);
  await page.goto('/uat/cases?case=UAT-001');
  await page.getByRole('button', { name: 'Copy as new test case', exact: true }).click();
  await page.getByLabel('Test case id', { exact: true }).fill(`UI-${Date.now()}`);
  const config = page.getByLabel('Test case configuration', { exact: true });
  const definition = JSON.parse(await config.inputValue());
  definition.steps.at(-1).expected[0].amount = '501.00';
  await config.fill(JSON.stringify(definition));
  await page.getByRole('button', { name: 'Save test case', exact: true }).click();
  await expect(page.getByText('Test case saved as a new immutable revision.')).toBeVisible();
  await page.getByRole('button', { name: 'Execute test case', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Execution details', exact: true })).toBeVisible();
  const id = new URL(page.url()).searchParams.get('run')!;
  await expect
    .poll(async () => (await (await request.get(`/api/v1/uat/runs/${id}`)).json()).status, {
      timeout: 30000,
    })
    .toBe('FAILED');
  await expect(page.getByText('Execution failed', { exact: true })).toBeVisible();
  const sqlStep = page.locator('.uat-steps > li').filter({ hasText: 'Database validation' }).last();
  await expect(sqlStep).toContainText('501.00');
  await expect(sqlStep).toContainText('500.00');
  await sqlStep.getByText('Inspect read-only SQL evidence', { exact: true }).click();
  await expect(sqlStep).toContainText('traceledger_reader');
  await expect(sqlStep).toContainText('SELECT');
  await page.goto(`/uat/executions?run=${id}`);
  await expect(page.getByText('Execution failed', { exact: true })).toBeVisible();
  await page.screenshot({ path: 'artifacts/phase3-uat-sql-failure.png', fullPage: true });
});

test('a failed browser step exposes its real screenshot and UAT pages remain accessible', async ({
  page,
  request,
}) => {
  const template = await (await request.get('/api/v1/uat/cases/UAT-001')).json();
  template.definition.steps = template.definition.steps.slice(0, 1);
  template.definition.steps[0].expected = {
    http_status: 409,
    message: 'Deliberately incorrect browser expectation',
  };
  const id = `UI-BROWSER-${Date.now()}`;
  const saved = await request.post('/api/v1/uat/cases', {
    data: {
      id,
      title: 'SIMULATED browser evidence check',
      description: 'Incorrect expectation must fail',
      requirement_ids: template.requirement_ids,
      definition: template.definition,
    },
  });
  expect(saved.status()).toBe(201);
  const queued = await (
    await request.post('/api/v1/uat/runs', {
      data: { case_id: id, idempotency_key: crypto.randomUUID() },
    })
  ).json();
  await page.goto(`/uat/executions?run=${queued.id}`);
  await expect(page.getByText('Execution failed', { exact: true })).toBeVisible();
  const image = page.getByRole('img', {
    name: 'Failure screenshot for browser step 1',
    exact: true,
  });
  await expect(image).toBeVisible();
  await expect
    .poll(() => image.evaluate((node: HTMLImageElement) => node.naturalWidth))
    .toBeGreaterThan(0);
  for (const route of ['requirements', 'cases', 'executions']) {
    await page.goto(`/uat/${route}`);
    await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
    expect(
      (await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa']).analyze()).violations,
    ).toEqual([]);
  }
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(`/uat/executions?run=${queued.id}`);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  const dialog = page.getByRole('dialog', { name: 'Execution details', exact: true });
  await expect(dialog).toBeVisible();
  const bounds = await dialog.boundingBox();
  expect(bounds!.x).toBeGreaterThanOrEqual(0);
  expect(bounds!.x + bounds!.width).toBeLessThanOrEqual(390);
  expect(bounds!.height).toBeLessThanOrEqual(844);
});

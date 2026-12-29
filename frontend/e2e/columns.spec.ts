import { expect, test } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';

test('CSV preview requires manual price mapping and confirmation, then migrates with exact reconciliation', async ({
  page,
  request,
}) => {
  await page.goto('/datasets');
  await page.getByRole('button', { name: 'Import dataset', exact: true }).click();
  await page
    .getByLabel('Dataset file', { exact: true })
    .setInputFiles('e2e/fixtures/synthetic-mapped.csv');
  await page.getByLabel('Data source', { exact: true }).selectOption('SYNTHETIC');
  const upload = page.waitForResponse(
    (response) =>
      response.url().includes('/api/v1/imports?') && response.request().method() === 'POST',
  );
  const previewRequest = page.waitForRequest((request) =>
    /\/api\/v1\/imports\/[a-f0-9-]+\/preview$/.test(request.url()),
  );
  await page.getByRole('button', { name: 'Preview dataset', exact: true }).click();
  expect((await upload).status()).toBe(202);
  const jobId = new URL((await previewRequest).url()).pathname.split('/').at(-2)!;
  const job = await (await request.get(`/api/v1/imports/${jobId}`)).json();
  expect(job.status).toBe('AWAITING_CONFIRMATION');
  await expect(page.getByRole('button', { name: 'Confirm import', exact: true })).toBeDisabled();
  await expect(page.getByRole('alert')).toContainText('Missing required mapping: Unit Price');
  await expect(page.getByLabel('CSV: Invoice ID', { exact: true })).toHaveValue('order_number');
  await page.getByLabel('CSV: Unit Price (GBP)', { exact: true }).selectOption('amount_each');
  await expect(page.getByLabel('CSV: Description', { exact: true })).toBeEnabled();
  await page.getByLabel('CSV: Description', { exact: true }).selectOption('notes');
  const normalized = page.getByRole('table', {
    name: 'Normalized preview and validation · CSV',
    exact: true,
  });
  await expect(normalized).toContainText('1.01');
  await expect(normalized).toContainText('invalid_quantity');
  await expect(normalized).toContainText('invalid_price');
  await expect(page.getByLabel('CSV: Description', { exact: true })).toHaveValue('notes');
  await expect(page.getByRole('button', { name: 'Confirm import', exact: true })).toBeEnabled();
  expect(
    (await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa']).analyze()).violations,
  ).toEqual([]);
  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await page.getByRole('button', { name: 'Confirm import', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Snapshot saved and locked' })).toBeVisible();
  await expect(
    page.getByText('2 accepted · 2 set aside for review', { exact: true }),
  ).toBeVisible();
  await page.getByRole('button', { name: 'Open dataset', exact: true }).click();
  const sid = new URL(page.url()).searchParams.get('dataset')!;
  const saved = await (await request.get(`/api/v1/datasets/${sid}/manifest`)).json();
  expect(saved.column_mapping.CSV.Price).toBe('amount_each');
  expect(saved.column_mapping.CSV.Description).toBe('notes');
  expect(saved.file_format).toBe('csv');
  await page.setViewportSize({ width: 1280, height: 900 });
  await page.goto(`/systems/legacy?dataset=${sid}`);
  await page.getByLabel('Search financial records').fill('SYN-MAP-001');
  await expect(page.getByRole('cell', { name: '£21.01', exact: true }).first()).toBeVisible();
  await page.goto(`/systems/migration?dataset=${sid}`);
  await page.getByRole('button', { name: 'Start migration', exact: true }).click();
  await expect(page.getByRole('dialog', { name: 'Record details', exact: true })).toBeVisible();
  const run = new URL(page.url()).searchParams.get('record')!;
  await expect
    .poll(
      async () => (await (await request.get(`/api/v1/finance/migrations/${run}`)).json()).status,
    )
    .toBe('SUCCEEDED');
  const report = await (await request.get(`/api/v1/finance/migrations/${run}`)).json();
  expect(report.metrics.migrated_lines).toBe(2);
  expect(report.metrics.quarantined_lines).toBe(2);
  expect(report.metrics.target_documents).toBe(1);
  expect(report.metrics.ar_entries).toBe(1);
  expect(report.metrics.gl_journals).toBe(1);
  expect(report.metrics.financial_variance).toBe('0.00');
  expect(report.metrics.duplicate_effects).toBe(0);
  await page.screenshot({ path: 'artifacts/phase35-csv-migration.png' });
});

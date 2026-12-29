import { expect, test } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';
import { createHash } from 'node:crypto';
import { readFile } from 'node:fs/promises';
import path from 'node:path';

const workbook = path.resolve('e2e/fixtures/synthetic-browser.xlsx');
let datasetId: string;

test.beforeAll(async ({ request }) => {
  const posted = await request.post(
    '/api/v1/imports?filename=synthetic-browser.xlsx&origin=SYNTHETIC',
    {
      data: await readFile(workbook),
      headers: { 'Content-Type': 'application/octet-stream' },
    },
  );
  expect(posted.status()).toBe(202);
  const job = await posted.json();
  const preview = job.preview;
  expect(
    (
      await request.post(`/api/v1/imports/${job.id}/confirm`, {
        data: { column_mapping: preview.column_mapping, mapping_digest: preview.mapping_digest },
      })
    ).status(),
  ).toBe(202);
  await expect
    .poll(
      async () => {
        const saved = await (await request.get(`/api/v1/imports/${job.id}`)).json();
        if (saved.status === 'SUCCEEDED') datasetId = saved.snapshot_id;
        return saved.status;
      },
      { timeout: 30000 },
    )
    .toBe('SUCCEEDED');
});

test('real upload, saved progress, transactions, review reasons, and provenance', async ({
  page,
}) => {
  const errors: string[] = [];
  page.on('pageerror', (error) => errors.push(error.message));
  await page.goto('/datasets');
  await page.getByRole('button', { name: 'Import dataset', exact: true }).click();
  await page.getByLabel('Dataset file').setInputFiles(workbook);
  await page.getByLabel('Data source', { exact: true }).selectOption('SYNTHETIC');
  await page.getByRole('button', { name: 'Preview dataset', exact: true }).click();
  await page.getByRole('button', { name: 'Confirm import', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Snapshot saved and locked' })).toBeVisible();
  await expect(
    page.getByText('5 accepted · 5 set aside for review', { exact: true }),
  ).toBeVisible();
  await page.getByRole('button', { name: 'Open dataset', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Transactions', exact: true })).toBeVisible();
  await expect(page.getByText('1–10 of 10 records', { exact: true })).toBeVisible();
  await page.getByLabel('Rows per page').selectOption('5');
  await expect(page.getByText('1–5 of 10 records', { exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Next page', exact: true }).click();
  await expect(page.getByText('6–10 of 10 records', { exact: true })).toBeVisible();
  await page.getByLabel('Filter by status').selectOption('ACCEPTED');
  await page.getByRole('textbox', { name: 'Search transactions' }).fill('SYN-0001');
  await expect(page.getByText('1–2 of 2 records', { exact: true })).toBeVisible();
  await expect(page.locator('tbody tr')).toHaveCount(2);
  await expect(page.locator('tbody tr').first()).toContainText('£1.01');
  await page.getByRole('button', { name: 'Inspect source row 1', exact: true }).click();
  await expect(
    page.getByRole('heading', { name: 'Original source values', exact: true }),
  ).toBeVisible();
  await expect(page.getByRole('dialog')).toContainText('SYNTHETIC_A · row 2');
  await page.keyboard.press('Escape');
  await expect(page.getByRole('dialog')).not.toBeVisible();

  await page.getByRole('link', { name: 'Validation', exact: true }).click();
  await expect(
    page.getByRole('heading', { name: 'Every selected row is accounted for' }),
  ).toBeVisible();
  await page.getByRole('link', { name: /Cancellation without a matched sale/ }).click();
  await expect(page.getByText('1–1 of 1 records', { exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Inspect source row 4', exact: true }).click();
  await expect(page.getByRole('dialog')).toContainText('unmatched_cancellation');
  await expect(page.getByRole('dialog')).toContainText('unsupported_negative_quantity');
  await page.getByRole('button', { name: 'Close panel', exact: true }).click();

  await page.getByRole('link', { name: 'Provenance', exact: true }).click();
  await expect(page.getByText('Manifest matches', { exact: true })).toBeVisible();
  await expect(page.getByText('synthetic-source-v1 · seed 314159', { exact: true })).toBeVisible();
  const downloadEvent = page.waitForEvent('download');
  await page.getByRole('button', { name: 'Download manifest', exact: true }).click();
  const download = await downloadEvent;
  await download.saveAs('artifacts/phase15-manifest-download.json');
  const downloaded = await readFile('artifacts/phase15-manifest-download.json');
  const detail = await (await page.request.get(`/api/v1/datasets/${datasetId}`)).json();
  expect(createHash('sha256').update(downloaded).digest('hex')).toBe(detail.manifest_sha256);

  await page.getByRole('link', { name: 'Overview', exact: true }).click();
  await expect(page.getByText('All systems connected', { exact: true })).toBeVisible();
  await expect(page.locator('.metric-card').first()).toContainText('10');
  await page.screenshot({ path: 'artifacts/phase15-overview-desktop.png', fullPage: true });
  expect(errors).toEqual([]);
});

test('invalid workbook produces an honest upload error', async ({ page }) => {
  await page.goto('/datasets');
  await page.getByRole('button', { name: 'Import dataset', exact: true }).click();
  await page.getByLabel('Dataset file').setInputFiles({
    name: 'invalid.xlsx',
    mimeType: 'application/octet-stream',
    buffer: Buffer.from('not a workbook'),
  });
  await page.getByLabel('Data source', { exact: true }).selectOption('SYNTHETIC');
  await page.getByRole('button', { name: 'Preview dataset', exact: true }).click();
  await expect(page.getByRole('dialog').getByRole('alert')).toContainText(
    'valid, unencrypted .xlsx',
  );
  await expect(page.getByRole('button', { name: 'Preview dataset', exact: true })).toBeEnabled();
});

test('failed ingestion is persisted and can be inspected again', async ({ page }) => {
  await page.goto('/datasets');
  await page.getByRole('button', { name: 'Import dataset', exact: true }).click();
  await page.getByLabel('Dataset file').setInputFiles(workbook);
  await page.getByLabel('Data source', { exact: true }).selectOption('PUBLIC');
  await page.getByRole('button', { name: 'Preview dataset', exact: true }).click();
  await page.getByRole('button', { name: 'Confirm import', exact: true }).click();
  await expect(page.getByRole('dialog').getByRole('alert')).toContainText(
    'cannot be imported as PUBLIC',
  );
  await expect(page.getByRole('button', { name: 'Upload a corrected file' })).toBeVisible();
  await page.getByRole('button', { name: 'Close panel', exact: true }).click();
  await expect(page.locator('.import-history')).toContainText('cannot be imported as PUBLIC');
});

test('empty searches stay empty without fabricated records', async ({ page }) => {
  await page.goto(`/transactions?dataset=${datasetId}`);
  await page.getByRole('textbox', { name: 'Search transactions' }).fill('no-such-invoice-xyz');
  await expect(page.getByRole('heading', { name: 'No matching records' })).toBeVisible();
  await expect(page.locator('tbody tr')).toHaveCount(0);
});

test('a real connection failure shows retry and recovers', async ({ page }) => {
  await page.route(/\/api\/v1\/datasets\?/, (route) => route.abort('connectionfailed'));
  await page.goto('/overview');
  await expect(page.getByRole('alert').first()).toContainText('We couldn’t load this view');
  await page.unroute(/\/api\/v1\/datasets\?/);
  await page.getByRole('button', { name: 'Retry', exact: true }).first().click();
  await expect(page.locator('.metric-card')).toHaveCount(4);
});

test('loading state waits for a real delayed backend response', async ({ page }) => {
  await page.route(/\/api\/v1\/datasets\?/, async (route) => {
    await new Promise((resolve) => setTimeout(resolve, 900));
    await route.continue();
  });
  await page.goto('/overview');
  await expect(page.getByRole('status').first()).toContainText('Loading');
  await expect(page.locator('.metric-card')).toHaveCount(4);
});

test('mobile navigation and tables fit a narrow viewport', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(`/overview?dataset=${datasetId}`);
  await expect(page.locator('.metric-card')).toHaveCount(4);
  await page.screenshot({ path: 'artifacts/phase15-overview-mobile.png', fullPage: true });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await page.getByRole('button', { name: 'Open navigation', exact: true }).click();
  await page.getByRole('link', { name: 'Transactions', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Transactions', exact: true })).toBeVisible();
  await expect(page.locator('tbody tr')).toHaveCount(10);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
});

test('workspace views and upload dialog pass the automated wcag 2 aa scan', async ({ page }) => {
  for (const view of [
    'overview',
    'datasets',
    'transactions',
    'validation',
    'quarantine',
    'provenance',
  ]) {
    await page.goto(`/${view}?dataset=${datasetId}`);
    await expect(page.locator('main h1')).toBeVisible();
    await expect(page.locator('main .loading-state')).toHaveCount(0);
    const result = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa']).analyze();
    expect(result.violations, `accessibility in ${view}`).toEqual([]);
  }
  await page.goto('/datasets');
  await page.getByRole('button', { name: 'Import dataset', exact: true }).click();
  const result = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa']).analyze();
  expect(result.violations, 'accessibility in upload dialog').toEqual([]);
});

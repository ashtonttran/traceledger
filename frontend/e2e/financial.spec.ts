import { expect, test } from '@playwright/test';
import type { Page } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';
import { readFile } from 'node:fs/promises';

async function operation(page: Page, mode: string, fields: Record<string, string>) {
  await page.getByRole('combobox', { name: 'Operation', exact: true }).selectOption(mode);
  for (const [key, val] of Object.entries(fields))
    await page.getByLabel(key, { exact: true }).fill(val);
  const form = page.locator('form').filter({
    has: page.getByRole('button', {
      name: /Create customer|Create product|Create sales order|Save order line|Record receipt|Allocate receipt|Issue credit memo|Reverse posted transaction/,
    }),
  });
  await form
    .getByRole('button', {
      name: /Create customer|Create product|Create sales order|Save order line|Record receipt|Allocate receipt|Issue credit memo|Reverse posted transaction/,
    })
    .click();
  const saved = page.getByText(/^Saved [a-f0-9-]{36}\./);
  await expect(saved).toBeVisible();
  return (await saved.innerText()).match(/[a-f0-9-]{36}/)![0];
}

test('browser creates an order, invoices it, applies cash and credit, and follows the ledgers', async ({
  page,
  request,
}) => {
  await page.goto('/systems/target');
  const customer = await operation(page, 'customer', { name: `SIMULATED browser ${Date.now()}` });
  const product = await operation(page, 'product', {
    description: 'SIMULATED browser item',
    'unit price': '50.00',
  });
  const order = await operation(page, 'order', { 'customer id': customer });
  await operation(page, 'line', {
    'order id': order,
    'product id': product,
    quantity: '10',
    'unit price': '50.00',
  });
  await page.getByLabel('Search financial records').fill(order);
  await page.getByRole('button', { name: 'Inspect', exact: true }).click();
  await expect(page.getByRole('dialog', { name: 'Record details', exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'fulfill', exact: true }).click();
  await expect(page.getByRole('alert')).toContainText('Invalid order state transition');
  await page.getByRole('button', { name: 'approve', exact: true }).click();
  await expect(page.getByText('APPROVED', { exact: true }).last()).toBeVisible();
  await page.getByRole('button', { name: 'fulfill', exact: true }).click();
  await expect(page.getByText('FULFILLED', { exact: true }).last()).toBeVisible();
  await page.getByRole('button', { name: 'invoice', exact: true }).click();
  await page.getByRole('link', { name: 'Open source invoice', exact: true }).click();
  const invoiceId = new URL(page.url()).searchParams.get('record')!;
  await expect
    .poll(
      async () =>
        (await (await request.get(`/api/v1/finance/invoices/${invoiceId}`)).json()).balance,
    )
    .toBe('500.00');
  await page.goto('/systems/target');
  const receipt = await operation(page, 'receipt', { 'customer id': customer, amount: '200.00' });
  await expect
    .poll(async () =>
      (
        await (await request.get(`/api/v1/finance/events?customer_id=${customer}`)).json()
      ).items.every((r: { status: string }) => r.status === 'PROCESSED'),
    )
    .toBe(true);
  await operation(page, 'allocation', {
    'invoice id': invoiceId,
    'receipt id': receipt,
    amount: '200.00',
  });
  await expect
    .poll(
      async () =>
        (await (await request.get(`/api/v1/finance/invoices/${invoiceId}`)).json()).balance,
    )
    .toBe('300.00');
  await operation(page, 'credit', {
    'invoice id': invoiceId,
    amount: '50.00',
    reason: 'SIMULATED browser return',
  });
  await expect
    .poll(
      async () =>
        (await (await request.get(`/api/v1/finance/invoices/${invoiceId}`)).json()).balance,
    )
    .toBe('250.00');
  await page.goto(`/systems/subledger?invoice_id=${invoiceId}`);
  await expect(page.getByRole('cell', { name: 'INVOICE_CREATED', exact: true })).toBeVisible();
  await expect(page.getByRole('cell', { name: 'RECEIPT_ALLOCATED', exact: true })).toBeVisible();
  await expect(page.getByRole('cell', { name: 'CREDIT_MEMO_POSTED', exact: true })).toBeVisible();
  await page.goto(`/systems/lineage?record=${invoiceId}`);
  await page
    .getByRole('link', { name: /^Inspect journal/ })
    .first()
    .click();
  await expect(page.getByRole('heading', { name: 'Record details', exact: true })).toBeVisible();
  await expect(page.getByRole('cell', { name: '1100', exact: true })).toBeVisible();
  await page.screenshot({ path: 'artifacts/phase2-general-ledger.png', fullPage: true });
  const related = await (await request.get(`/api/v1/finance/lineage/${invoiceId}`)).json();
  expect(related.ar_entries).toHaveLength(3);
  expect(related.journals).toHaveLength(3);
});

test('historical migration and rerun preserve source population, financial effects and lineage', async ({
  page,
  request,
}) => {
  const uploaded = await request.post(
    '/api/v1/imports?filename=synthetic-browser.xlsx&origin=SYNTHETIC',
    {
      data: await readFile('e2e/fixtures/synthetic-browser.xlsx'),
      headers: { 'Content-Type': 'application/octet-stream' },
    },
  );
  const job = await uploaded.json();
  const preview = job.preview;
  expect(
    (
      await request.post(`/api/v1/imports/${job.id}/confirm`, {
        data: { column_mapping: preview.column_mapping, mapping_digest: preview.mapping_digest },
      })
    ).status(),
  ).toBe(202);
  let snapshot = '';
  await expect
    .poll(async () => {
      const saved = await (await request.get(`/api/v1/imports/${job.id}`)).json();
      snapshot = saved.snapshot_id;
      return saved.status;
    })
    .toBe('SUCCEEDED');
  await page.goto(`/systems/legacy?dataset=${snapshot}`);
  await expect(page.getByRole('heading', { name: 'Legacy ERP', exact: true })).toBeVisible();
  await page.getByLabel('Search financial records').fill('SYN-0001');
  await expect(page.getByRole('cell', { name: '£2.02', exact: true })).toBeVisible();
  await page.goto(`/systems/migration?dataset=${snapshot}`);
  for (let n = 0; n < 2; n++) {
    await page.getByRole('button', { name: 'Start migration', exact: true }).click();
    await expect(page.getByRole('heading', { name: 'Record details', exact: true })).toBeVisible();
    const run = new URL(page.url()).searchParams.get('record');
    await expect
      .poll(
        async () => (await (await request.get(`/api/v1/finance/migrations/${run}`)).json()).status,
        { timeout: 30000 },
      )
      .toBe('SUCCEEDED');
    const report = await (await request.get(`/api/v1/finance/migrations/${run}`)).json();
    expect(report.metrics.migrated_lines).toBe(5);
    expect(report.metrics.gl_journals).toBe(4);
    expect(report.metrics.duplicate_effects).toBe(0);
    expect(report.metrics.financial_variance).toBe('0.00');
    expect(report.stages).toHaveLength(8);
    if (n === 0) await page.getByRole('button', { name: 'Close panel', exact: true }).click();
  }
  const review = page
    .locator('section')
    .filter({ has: page.getByRole('heading', { name: 'Migration review records', exact: true }) })
    .last();
  await review.getByRole('button', { name: 'Inspect', exact: true }).first().click();
  await expect(page.getByRole('dialog', { name: 'Source record', exact: true })).toBeVisible();
  await page.keyboard.press('Escape');
});

test('financial views expose actual empty, loading, error, mobile and accessible states', async ({
  page,
}) => {
  for (const [path, title] of [
    ['legacy', 'Legacy ERP'],
    ['target', 'Target ERP'],
    ['subledger', 'Accounts receivable'],
    ['general-ledger', 'General ledger'],
    ['migration', 'Migration'],
    ['integration', 'Integration'],
  ]) {
    await page.goto(`/systems/${path}`);
    await expect(page.getByRole('heading', { name: title, exact: true })).toBeVisible();
    await expect(page.getByText('Loading financial records…')).toBeHidden();
    expect(
      (await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa']).analyze()).violations,
    ).toEqual([]);
  }
  await page.getByLabel('Search financial records').fill('NO-SUCH-SIMULATED-TRANSACTION');
  await expect(
    page.getByText('No matching records. Try another filter or create a simulated transaction.'),
  ).toBeVisible();
  await page.route('**/api/v1/finance/events?**', (r) => r.abort());
  await page.getByRole('button', { name: 'Refresh records', exact: true }).click();
  await expect(page.getByRole('alert')).toBeVisible();
  await page.unroute('**/api/v1/finance/events?**');
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/systems/general-ledger');
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(
    true,
  );
});

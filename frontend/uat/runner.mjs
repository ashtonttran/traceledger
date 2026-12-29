// Browser-only adapter. No SQL, financial calculations, user scripts, or mocked responses.
import { chromium } from '@playwright/test';
import readline from 'node:readline';
import fs from 'node:fs/promises';

const forms = {
  customer: ['Create customer', '/customers', 'customer_id'],
  product: ['Create product', '/products', 'product_id'],
  order: ['Create sales order', '/orders', 'order_id'],
  line: ['Save order line', null, 'line_id'],
  receipt: ['Record receipt', '/receipts', 'receipt_id'],
  allocation: ['Allocate receipt', null, 'allocation_id'],
  credit: ['Issue credit memo', null, 'credit_id'],
};
let browser, page, base;
async function responseFor(path, perform) {
  const pending = page.waitForResponse(
    (r) =>
      new URL(r.url()).pathname === `/api/v1/finance${path}` && r.request().method() === 'POST',
    { timeout: 15000 },
  );
  await perform();
  return pending;
}
async function step(action, inputs) {
  let response;
  if (Object.hasOwn(forms, action)) {
    const [button, endpoint, capture] = forms[action];
    await page.goto(`${base}/systems/target`);
    await page.getByRole('combobox', { name: 'Operation', exact: true }).selectOption(action);
    for (const [key, value] of Object.entries(inputs))
      await page.getByLabel(key.replaceAll('_', ' '), { exact: true }).fill(value);
    const path =
      endpoint ??
      (action === 'line'
        ? `/orders/${inputs.order_id}/lines`
        : `/invoices/${inputs.invoice_id}/adjustments`);
    response = await responseFor(path, () =>
      page.getByRole('button', { name: button, exact: true }).click(),
    );
    const body = await response.json();
    if (response.ok()) {
      if (typeof body.id !== 'string') throw new Error('Missing identifier');
      await page.getByText(new RegExp(`^Saved ${body.id}\\.`)).waitFor();
      return { actual: { http_status: response.status() }, entities: { [capture]: body.id } };
    }
  } else if (['approve', 'fulfill', 'invoice'].includes(action)) {
    await page.goto(`${base}/systems/target?resource=orders&record=${inputs.order_id}`);
    response = await responseFor(`/orders/${inputs.order_id}/${action}`, () =>
      page.getByRole('button', { name: action, exact: true }).click(),
    );
    const body = await response.json();
    if (response.ok()) {
      if (action === 'invoice') {
        await page.getByRole('link', { name: 'Open source invoice', exact: true }).waitFor();
        return { actual: { http_status: response.status() }, entities: { invoice_id: body.id } };
      }
      await page
        .getByText(action === 'approve' ? 'APPROVED' : 'FULFILLED', { exact: true })
        .last()
        .waitFor();
      return { actual: { http_status: response.status() } };
    }
  } else throw new Error('Action not allowlisted');
  const message = await page.getByRole('alert').last().innerText();
  return { actual: { http_status: response.status(), message } };
}

for await (const line of readline.createInterface({ input: process.stdin })) {
  let requestId;
  try {
    const request = JSON.parse(line);
    requestId = request.request_id;
    let result = {};
    if (request.command === 'init') {
      const url = new URL(request.base_url);
      if (
        !['127.0.0.1', 'localhost'].includes(url.hostname) ||
        url.username ||
        url.password ||
        url.search ||
        url.hash ||
        url.pathname !== '/' ||
        !['http:', 'https:'].includes(url.protocol)
      )
        throw new Error('Only the configured local system is supported');
      base = url.origin;
      browser = await chromium.launch({ headless: true, args: ['--no-sandbox'] });
      const context = await browser.newContext({
        timezoneId: 'UTC',
        viewport: { width: 1280, height: 900 },
      });
      page = await context.newPage();
      page.setDefaultTimeout(15000);
      await page.clock.setFixedTime(new Date(`${request.posting_date}T12:00:00Z`));
    } else if (request.command === 'step') result = await step(request.action, request.inputs);
    else if (request.command === 'screenshot') {
      try {
        await fs.access(request.path);
      } catch {
        await page.locator('main').screenshot({ path: request.path, timeout: 5000 });
      }
    } else if (request.command === 'close') {
      await browser?.close();
      process.stdout.write(`${JSON.stringify({ request_id: requestId })}\n`);
      break;
    } else throw new Error('Unknown command');
    process.stdout.write(`${JSON.stringify({ ...result, request_id: requestId })}\n`);
  } catch {
    // Neither request payloads, environment variables nor raw browser errors enter logs.
    process.stdout.write(
      `${JSON.stringify({ error: 'Browser interaction failed', request_id: requestId })}\n`,
    );
  }
}

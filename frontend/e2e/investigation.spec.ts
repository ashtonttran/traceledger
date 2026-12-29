import { expect, test } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';

test('a genuine UAT failure is investigated, documented, and resolved only after a linked successful retest', async ({
  page,
  request,
}) => {
  test.setTimeout(90000);
  const original = await (await request.get('/api/v1/uat/cases/UAT-001')).json();
  const id = `INV-UI-${Date.now()}`;
  const definition = structuredClone(original.definition);
  definition.steps.at(-1).expected[0].amount = '501.00';
  expect(
    (
      await request.post('/api/v1/uat/cases', {
        data: {
          id,
          title: 'SIMULATED independent expectation review',
          description: 'A wrong expected amount must fail; revising it is recorded explicitly.',
          requirement_ids: original.requirement_ids,
          definition,
        },
      })
    ).status(),
  ).toBe(201);
  await page.goto(`/uat/cases?case=${id}`);
  await page.getByRole('button', { name: 'Execute test case', exact: true }).click();
  await expect(page.getByText('Execution failed', { exact: true })).toBeVisible({ timeout: 30000 });
  const failedRun = new URL(page.url()).searchParams.get('run')!;
  await page
    .getByRole('button', { name: 'Investigate and trace transaction', exact: true })
    .click();
  const investigation = page.getByRole('dialog', { name: 'Investigation details', exact: true });
  await expect(investigation.getByText('COMPLETE', { exact: true })).toBeVisible({
    timeout: 30000,
  });
  await expect(investigation).toContainText('No financial cause can be established');
  await expect(investigation).toContainText('501.00');
  await expect(investigation).toContainText('500.00');
  await investigation.getByLabel('Trace stage', { exact: true }).selectOption('orders');
  await expect(investigation.getByText('1 observed records', { exact: true })).toBeVisible();
  await investigation.getByText('Supporting SQL evidence', { exact: true }).click();
  await expect(investigation).toContainText('SELECT');
  await expect(investigation).toContainText('traceledger_reader');
  expect(
    (await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa']).analyze()).violations,
  ).toEqual([]);
  await investigation
    .getByRole('button', { name: /^View defect DEF-/ })
    .first()
    .click();
  const findingId = new URL(page.url()).searchParams.get('finding')!;
  const finding = page.getByRole('dialog', { name: 'Defect details', exact: true });
  await expect(finding).toContainText('MEDIUM');
  await expect(finding).toContainText('business logic');
  await finding.getByRole('link', { name: 'Inspect linked test case', exact: true }).click();
  await page.getByRole('button', { name: 'Edit case as new revision', exact: true }).click();
  const editor = page.getByLabel('Test case configuration', { exact: true });
  const revised = JSON.parse(await editor.inputValue());
  revised.steps.at(-1).expected[0].amount = '500.00';
  await editor.fill(JSON.stringify(revised));
  await page.getByRole('button', { name: 'Save test case', exact: true }).click();
  await expect(page.getByText('Test case saved as a new immutable revision.')).toBeVisible();
  await page.goto(`/uat/executions?finding=${findingId}`);
  await page
    .getByLabel('Correction or retest note', { exact: true })
    .fill('Corrected the independently specified expectation. The system already produced 500.00.');
  await page.getByRole('button', { name: 'Mark ready for retest', exact: true }).click();
  await expect(page.getByRole('button', { name: 'Run linked retest', exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Run linked retest', exact: true }).click();
  await expect(page.getByText('Execution passed', { exact: true })).toBeVisible({ timeout: 30000 });
  const retestRun = new URL(page.url()).searchParams.get('run')!;
  expect(retestRun).not.toBe(failedRun);
  await expect
    .poll(
      async () =>
        (await (await request.get(`/api/v1/assurance/findings/${findingId}`)).json()).status,
      { timeout: 30000 },
    )
    .toBe('RESOLVED');
  expect((await (await request.get(`/api/v1/uat/runs/${failedRun}`)).json()).status).toBe('FAILED');
  await page.goto(`/uat/executions?finding=${findingId}`);
  await expect(page.getByRole('dialog', { name: 'Defect details', exact: true })).toContainText(
    'resolved',
  );
  await expect(page.getByRole('dialog')).toContainText('expectations changed');
  await expect(page.getByRole('dialog')).toContainText('501.00');
  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await page.screenshot({ path: 'artifacts/phase4-resolved-defect.png' });
});

test('reconciliation and severity rules use existing modal controls', async ({ page }) => {
  await page.goto('/uat/executions');
  await page.getByRole('button', { name: 'Risk severity rules', exact: true }).click();
  const rules = page.getByRole('dialog', { name: 'Risk severity rules', exact: true });
  await expect(rules.getByLabel('BALANCE severity', { exact: true })).toHaveValue('CRITICAL');
  expect(
    (await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa']).analyze()).violations,
  ).toEqual([]);
  await page.keyboard.press('Escape');
  await page.getByRole('button', { name: 'Reconcile a transaction', exact: true }).click();
  await page
    .getByLabel('Transaction identifier', { exact: true })
    .fill('SIMULATED-MISSING-TRANSACTION');
  await page.getByRole('button', { name: 'Start reconciliation', exact: true }).click();
  const investigation = page.getByRole('dialog', { name: 'Investigation details', exact: true });
  await expect(investigation.getByText('COMPLETE', { exact: true })).toBeVisible({
    timeout: 30000,
  });
  await expect(investigation).toContainText('no transaction evidence');
  await expect(investigation).toContainText('No financial cause can be established');
  await expect(investigation.getByRole('button', { name: /^View defect DEF-/ })).toHaveCount(1);
});

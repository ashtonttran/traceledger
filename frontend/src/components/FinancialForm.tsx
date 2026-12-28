import { useState } from 'react';
import type { FormEvent } from 'react';
import { api, useApi } from '../lib/api';
import type { Row, Results } from './FinancialTable';
import { label } from './FinancialTable';
import { Button, Panel } from './ui';
type Action = { title: string; endpoint: string; fields: string[] };
const actions: Record<string, Action> = {
  customer: { title: 'Create customer', endpoint: '/customers', fields: ['name'] },
  product: {
    title: 'Create product',
    endpoint: '/products',
    fields: ['description', 'unit_price'],
  },
  order: { title: 'Create sales order', endpoint: '/orders', fields: ['customer_id'] },
  line: {
    title: 'Save order line',
    endpoint: '/orders/{order_id}/lines',
    fields: ['order_id', 'product_id', 'quantity', 'unit_price', 'line_id_optional'],
  },
  receipt: {
    title: 'Record receipt',
    endpoint: '/receipts',
    fields: ['customer_id', 'amount', 'posting_date'],
  },
  allocation: {
    title: 'Allocate receipt',
    endpoint: '/invoices/{invoice_id}/adjustments',
    fields: ['invoice_id', 'receipt_id', 'amount', 'posting_date'],
  },
  credit: {
    title: 'Issue credit memo',
    endpoint: '/invoices/{invoice_id}/adjustments',
    fields: ['invoice_id', 'amount', 'reason', 'posting_date'],
  },
  reversal: {
    title: 'Reverse posted transaction',
    endpoint: '/entries/{entry_id}/reverse',
    fields: ['entry_id', 'posting_date'],
  },
};

export function BusinessForm({ done }: { done: () => void }) {
  const [mode, setMode] = useState('customer');
  const [error, setError] = useState('');
  const [result, setResult] = useState('');
  const [busy, setBusy] = useState(false);
  const customers = useApi<Results>('/finance/customers?page_size=100');
  const products = useApi<Results>('/finance/products?page_size=100');
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setError('');
    setResult('');
    setBusy(true);
    const data = new FormData(e.currentTarget);
    const body: Row = Object.fromEntries(data.entries());
    let endpoint = actions[mode].endpoint;
    let method = 'POST';
    for (const k of ['order_id', 'invoice_id', 'entry_id'])
      if (endpoint.includes(`{${k}}`)) {
        endpoint = endpoint.replace(`{${k}}`, encodeURIComponent(String(body[k])));
        delete body[k];
      }
    if (body.line_id_optional) {
      endpoint += `/${encodeURIComponent(String(body.line_id_optional))}`;
      method = 'PUT';
    }
    delete body.line_id_optional;
    if ('quantity' in body) body.quantity = Number(body.quantity);
    try {
      const saved = await api<Row>(`/finance${endpoint}`, {
        method,
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      });
      setResult(
        `Saved ${String(saved.id ?? saved.event_id)}. Financial postings run in the background; inspect integration for their status.`,
      );
      done();
      customers.refresh();
      products.refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to save');
    } finally {
      setBusy(false);
    }
  }
  return (
    <Panel
      title="Practice business operations"
      subtitle="Use actual record identifiers from the tables. Only draft order lines can change; posted transactions require reversals."
    >
      <label className="financial-field">
        Operation
        <select
          value={mode}
          onChange={(e) => {
            setMode(e.target.value);
            setError('');
            setResult('');
          }}
        >
          {Object.entries(actions).map(([k, a]) => (
            <option value={k} key={k}>
              {a.title}
            </option>
          ))}
        </select>
      </label>
      <form className="financial-form" onSubmit={(e) => void submit(e)} key={mode}>
        {actions[mode].fields.map((k) => (
          <label className="financial-field" key={k}>
            {label(k)}
            <input
              name={k}
              aria-label={label(k)}
              required={!k.endsWith('_optional')}
              type={k === 'posting_date' ? 'date' : k === 'quantity' ? 'number' : 'text'}
              min={k === 'quantity' ? '1' : undefined}
              step={k === 'quantity' ? '1' : undefined}
              defaultValue={
                k === 'posting_date' ? new Date().toLocaleDateString('en-CA') : undefined
              }
              list={
                k === 'customer_id'
                  ? 'financial-customers'
                  : k === 'product_id'
                    ? 'financial-products'
                    : undefined
              }
            />
          </label>
        ))}
        <datalist id="financial-customers">
          {customers.data?.items.map((c) => (
            <option value={String(c.id)} key={String(c.id)}>
              {String(c.name)}
            </option>
          ))}
        </datalist>
        <datalist id="financial-products">
          {products.data?.items.map((c) => (
            <option value={String(c.id)} key={String(c.id)}>
              {String(c.description)}
            </option>
          ))}
        </datalist>
        <Button tone="primary" disabled={busy} type="submit">
          {busy ? 'Saving…' : actions[mode].title}
        </Button>
      </form>
      {error && (
        <p role="alert" className="financial-error">
          {error}
        </p>
      )}
      {result && (
        <p role="status" className="financial-notice">
          {result}
        </p>
      )}
    </Panel>
  );
}

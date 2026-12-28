import type { ReactNode } from 'react';
import { money } from '../lib/format';
import { Badge, Button } from './ui';
export type Row = Record<string, unknown>;
export type Results = { items: Row[]; total: number; page: number; page_size: number };
export const columns: Record<string, string[]> = {
  orders: ['id', 'customer_id', 'status', 'created_at'],
  invoices: [
    'id',
    'source_invoice_number',
    'customer_id',
    'amount',
    'balance',
    'status',
    'due_date',
  ],
  customers: ['id', 'name', 'source_key', 'metadata_origin'],
  products: ['id', 'description', 'unit_price', 'metadata_origin'],
  receipts: ['id', 'customer_id', 'amount', 'posting_date'],
  credits: ['id', 'invoice_id', 'amount', 'reason', 'posting_date'],
  entries: [
    'id',
    'customer_id',
    'invoice_id',
    'transaction_type',
    'amount',
    'unapplied_amount',
    'posting_date',
    'posting_status',
  ],
  journals: [
    'id',
    'source_document_id',
    'period_code',
    'posting_status',
    'reversal_of',
    'accounting_date',
  ],
  accounts: ['code', 'name', 'account_type', 'normal_balance', 'debits', 'credits', 'net_debit'],
  periods: ['code', 'starts_on', 'ends_on', 'status'],
  mappings: ['version', 'event_type', 'debit_account', 'credit_account'],
  migrations: [
    'id',
    'snapshot_id',
    'status',
    'stage',
    'source_count',
    'accepted_count',
    'quarantined_count',
    'started_at',
    'finished_at',
  ],
  events: [
    'id',
    'event_type',
    'boundary',
    'source_entity_id',
    'status',
    'retry_count',
    'error_details',
  ],
  legacyInvoices: [
    'invoice_number',
    'source_lines',
    'accepted_lines',
    'accepted_amount',
    'invoice_at',
    'cancellation',
    'source_customers',
  ],
  lines: [
    'id',
    'invoice_number',
    'stock_code',
    'quantity',
    'unit_price',
    'amount_gbp',
    'disposition',
    'cancellation',
    'reasons',
  ],
  legacyCatalog: ['source_identifier', 'source_lines', 'accepted_amount'],
};
const amountKeys = new Set([
  'amount',
  'balance',
  'accepted_amount',
  'amount_gbp',
  'unapplied_amount',
  'unapplied',
  'debit',
  'credit',
  'debits',
  'credits',
  'net_debit',
  'ar_balance',
  'open_invoices',
  'overdue',
  'unapplied_receipts',
  'applied_receipts',
  'gl_ar',
  'ar_gl_variance',
]);
export function label(key: string) {
  return key.replaceAll('_', ' ');
}
export function value(key: string, item: unknown): ReactNode {
  if (item === null || item === undefined) return '—';
  if (amountKeys.has(key)) return money(String(item));
  if (key === 'unit_price') return `GBP ${String(item)}`;
  if (typeof item === 'boolean') return item ? 'yes' : 'no';
  if (typeof item === 'object') return JSON.stringify(item);
  if (['status', 'posting_status', 'disposition'].includes(key))
    return <Badge>{String(item)}</Badge>;
  return String(item);
}

export function DataTable({
  items,
  fields,
  inspect,
}: {
  items: Row[];
  fields: string[];
  inspect?: (id: string) => void;
}) {
  return (
    <div className="table-scroll">
      <table>
        <caption className="sr-only">Financial records from PostgreSQL</caption>
        <thead>
          <tr>
            {fields.map((k) => (
              <th scope="col" key={k}>
                {label(k)}
              </th>
            ))}
            {inspect && <th scope="col">Details</th>}
          </tr>
        </thead>
        <tbody>
          {items.map((r, index) => (
            <tr key={String(r.id ?? r.code ?? index)}>
              {fields.map((k) => (
                <td key={k} className={k.endsWith('_id') || k === 'id' ? 'financial-id' : ''}>
                  {value(k, r[k])}
                </td>
              ))}
              {inspect && (
                <td>
                  <Button onClick={() => inspect(String(r.id ?? r.code))}>Inspect</Button>
                </td>
              )}
            </tr>
          ))}
        </tbody>
      </table>
      {!items.length && (
        <p className="financial-empty">
          No matching records. Try another filter or create a simulated transaction.
        </p>
      )}
    </div>
  );
}

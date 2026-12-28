import { useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { useWorkspace } from '../context';
import { api, useApi } from '../lib/api';
import { Button, PageHeading, Panel } from '../components/ui';
import type { Row, Results } from '../components/FinancialTable';
import { columns, label, value, DataTable } from '../components/FinancialTable';
import { BusinessForm } from '../components/FinancialForm';
import { RecordDetail } from '../components/FinancialDetail';
import { RecordDrawer } from '../components/RecordDrawer';

type Kind = 'legacy' | 'target' | 'subledger' | 'general-ledger' | 'migration' | 'integration';
const definitions: Record<Kind, { title: string; description: string; tabs: string[] }> = {
  legacy: {
    title: 'Legacy ERP',
    description:
      'Original historical records, grouped into invoices. Review records stay visible. Accepted amounts do not include rejected lines.',
    tabs: ['invoices', 'lines', 'customers', 'products'],
  },
  target: {
    title: 'Target ERP',
    description:
      'Practice sales and payment workflows. All new business activity is simulated; no real invoices or payments are sent.',
    tabs: ['orders', 'invoices', 'customers', 'products', 'receipts', 'credits'],
  },
  subledger: {
    title: 'Accounts receivable',
    description:
      'What customers owe, calculated from posted transactions. Due dates and aging terms are simulated.',
    tabs: ['entries', 'invoices', 'customers'],
  },
  'general-ledger': {
    title: 'General ledger',
    description:
      'Independent double-entry postings, account balances, and original reversal history.',
    tabs: ['journals', 'accounts', 'periods', 'mappings'],
  },
  migration: {
    title: 'Migration',
    description:
      'Move an immutable dataset snapshot into the target system. Saved stages and reconciliation show the actual result.',
    tabs: ['migrations'],
  },
  integration: {
    title: 'Integration',
    description:
      'Follow durable events from ERP to receivables and the general ledger. Failed events retain their history.',
    tabs: ['events'],
  },
};
export function Financial({ kind }: { kind: Kind }) {
  const definition = definitions[kind];
  const workspace = useWorkspace();
  const [params, setParams] = useSearchParams();
  const requested = params.get('resource');
  const resource =
    requested && definition.tabs.includes(requested) ? requested : definition.tabs[0];
  const statusOptions =
    kind === 'legacy'
      ? ['YES', 'NO']
      : ((
          {
            orders: ['DRAFT', 'APPROVED', 'FULFILLED', 'INVOICED', 'CANCELLED'],
            invoices: ['PENDING', 'OPEN', 'PARTIALLY_PAID', 'PAID', 'REVERSED'],
            entries: ['POSTED'],
            journals: ['POSTED'],
            migrations: ['PENDING', 'RUNNING', 'INTEGRATING', 'SUCCEEDED', 'FAILED'],
            events: ['PENDING', 'PROCESSING', 'PROCESSED', 'FAILED', 'DEAD_LETTERED'],
          } as Record<string, string[]>
        )[resource] ?? []);
  const [q, setQ] = useState('');
  const [status, setStatus] = useState('');
  const [eventType, setEventType] = useState('');
  const [period, setPeriod] = useState('');
  const [account, setAccount] = useState('');
  const [customer, setCustomer] = useState('');
  const [product, setProduct] = useState('');
  const [fromDate, setFromDate] = useState('');
  const [toDate, setToDate] = useState('');
  const [page, setPage] = useState(1);
  const [message, setMessage] = useState('');
  const [busy, setBusy] = useState(false);
  const [originalRow, setOriginalRow] = useState<string>();
  const query = new URLSearchParams({
    page: String(page),
    page_size: '25',
    q,
    status,
    event_type: eventType,
    period,
    account,
  });
  if (params.get('customer_id')) query.set('customer_id', params.get('customer_id')!);
  if (params.get('invoice_id')) query.set('invoice_id', params.get('invoice_id')!);
  if (kind === 'legacy') {
    query.set('snapshot_id', workspace.selectedId ?? '');
    query.set('view', resource);
    query.set('cancellation', status || 'ALL');
    query.set('customer', customer);
    query.set('product', product);
    if (fromDate) query.set('from_date', fromDate);
    if (toDate) query.set('to_date', toDate);
  }
  const url = `/finance/${kind === 'legacy' ? 'legacy' : resource}?${query}`;
  const result = useApi<Results>(kind === 'legacy' && !workspace.selectedId ? null : url, 4000);
  const summary = useApi<Row>(
    kind === 'subledger' || kind === 'general-ledger' ? '/finance/summary' : null,
    4000,
  );
  const fields =
    kind === 'legacy'
      ? columns[
          resource === 'invoices'
            ? 'legacyInvoices'
            : resource === 'lines'
              ? 'lines'
              : 'legacyCatalog'
        ]
      : columns[resource];
  function select(k: string, v: string) {
    setParams((p) => {
      const n = new URLSearchParams(p);
      n.set(k, v);
      if (k === 'resource') {
        n.delete('record');
        n.delete('customer_id');
        n.delete('invoice_id');
      }
      return n;
    });
  }
  async function start() {
    if (!workspace.selectedId) return;
    setBusy(true);
    setMessage('');
    try {
      const run = await api<Row>('/finance/migrations', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ snapshot_id: workspace.selectedId }),
      });
      select('record', String(run.id));
      result.refresh();
    } catch (err) {
      setMessage(err instanceof Error ? err.message : 'Unable to start');
    } finally {
      setBusy(false);
    }
  }
  async function exportRows() {
    setMessage('');
    try {
      const r = await fetch(`/api/v1${url}&export=true`);
      if (!r.ok) throw new Error('Export failed. Please retry.');
      const a = document.createElement('a');
      a.href = URL.createObjectURL(await r.blob());
      a.download = `traceledger-${resource}.csv`;
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 1000);
      setMessage(
        `Exported up to 10,000 filtered records (${r.headers.get('X-Total-Count')} matching records).`,
      );
    } catch (err) {
      setMessage(err instanceof Error ? err.message : 'Export failed');
    }
  }
  return (
    <>
      <PageHeading
        eyebrow="Financial systems · simulated"
        title={definition.title}
        description={definition.description}
      />
      {kind === 'target' && <BusinessForm done={result.refresh} />}
      {kind === 'migration' && (
        <Panel
          title="Start a migration"
          subtitle="The active dataset above selects the immutable snapshot. Repeating a snapshot reuses target records and financial effects."
        >
          <Button
            disabled={busy || !workspace.selectedId}
            tone="primary"
            onClick={() => void start()}
          >
            Start migration
          </Button>
        </Panel>
      )}
      {summary.error && <p role="alert">{summary.error}</p>}
      {summary.data && (
        <Panel
          title="Posted financial balances"
          subtitle="Workspace totals in GBP, calculated from posted ledger entries. Filters below apply to the record table. Aging uses simulated due dates."
        >
          <dl className="financial-metrics">
            {(kind === 'subledger'
              ? [
                  'ar_balance',
                  'open_invoices',
                  'overdue',
                  'applied_receipts',
                  'unapplied_receipts',
                  'ar_gl_variance',
                ]
              : ['debits', 'credits', 'gl_ar', 'ar_gl_variance']
            ).map((k) => (
              <div key={k}>
                <dt>{label(k)}</dt>
                <dd>{value(k, summary.data![k])}</dd>
              </div>
            ))}
          </dl>
          {kind === 'subledger' && (
            <>
              <h3>Receivables aging</h3>
              <DataTable
                items={summary.data.aging as Row[]}
                fields={['name', 'min_days', 'max_days', 'amount']}
              />
              <h3>Customer balances (first 100 customers)</h3>
              <DataTable
                items={summary.data.customers as Row[]}
                fields={['id', 'name', 'balance', 'unapplied']}
                inspect={(id) =>
                  setParams((p) => {
                    const n = new URLSearchParams(p);
                    n.set('customer_id', id);
                    n.delete('record');
                    return n;
                  })
                }
              />
            </>
          )}
        </Panel>
      )}
      <Panel
        title="Explore records"
        subtitle="Search, filters, pagination, and financial totals come from PostgreSQL."
      >
        <div className="financial-tabs">
          {definition.tabs.map((t) => (
            <Button
              key={t}
              tone={resource === t ? 'primary' : 'secondary'}
              onClick={() => {
                select('resource', t);
                setPage(1);
                setStatus('');
              }}
            >
              {label(t)}
            </Button>
          ))}
        </div>
        <div className="financial-form">
          <label className="financial-field">
            Search records
            <input
              aria-label="Search financial records"
              value={q}
              onChange={(e) => {
                setQ(e.target.value);
                setPage(1);
              }}
            />
          </label>
          {statusOptions.length > 0 && (
            <label className="financial-field">
              {kind === 'legacy' ? 'Cancellation' : 'Status'}
              <select
                aria-label="Financial status"
                value={status}
                onChange={(e) => {
                  setStatus(e.target.value);
                  setPage(1);
                }}
              >
                <option value="">All</option>
                {statusOptions.map((s) => (
                  <option value={s} key={s}>
                    {s}
                  </option>
                ))}
              </select>
            </label>
          )}
          {kind === 'integration' && (
            <label className="financial-field">
              Event type
              <select
                value={eventType}
                onChange={(e) => {
                  setEventType(e.target.value);
                  setPage(1);
                }}
              >
                <option value="">All types</option>
                {[
                  'INVOICE_CREATED',
                  'INVOICE_POSTED',
                  'RECEIPT_RECORDED',
                  'RECEIPT_ALLOCATED',
                  'CREDIT_MEMO_POSTED',
                  'TRANSACTION_REVERSED',
                  'JOURNAL_POSTED',
                ].map((s) => (
                  <option key={s}>{s}</option>
                ))}
              </select>
            </label>
          )}
          {['entries', 'journals', 'accounts', 'events'].includes(resource) &&
            kind !== 'legacy' && (
              <label className="financial-field">
                Period (YYYY-MM)
                <input
                  value={period}
                  onChange={(e) => {
                    setPeriod(e.target.value);
                    setPage(1);
                  }}
                />
              </label>
            )}
          {kind === 'general-ledger' && ['journals', 'accounts'].includes(resource) && (
            <label className="financial-field">
              Account code
              <input
                value={account}
                onChange={(e) => {
                  setAccount(e.target.value);
                  setPage(1);
                }}
              />
            </label>
          )}
          {kind === 'legacy' && (
            <>
              {[
                ['Customer filter', customer, setCustomer],
                ['Product filter', product, setProduct],
                ['From date', fromDate, setFromDate],
                ['To date', toDate, setToDate],
              ].map(([name, v, setter]) => (
                <label className="financial-field" key={String(name)}>
                  {String(name)}
                  <input
                    type={String(name).includes('date') ? 'date' : 'text'}
                    value={v as string}
                    onChange={(e) => {
                      (setter as (v: string) => void)(e.target.value);
                      setPage(1);
                    }}
                  />
                </label>
              ))}
            </>
          )}
          {kind !== 'legacy' && (
            <Button onClick={() => void exportRows()}>Export filtered CSV</Button>
          )}
          <Button onClick={result.refresh}>Refresh records</Button>
        </div>
        {(params.get('customer_id') || params.get('invoice_id')) && (
          <p>
            Filtered source: {params.get('customer_id') || params.get('invoice_id')}{' '}
            <Button
              onClick={() =>
                setParams((p) => {
                  const n = new URLSearchParams(p);
                  n.delete('customer_id');
                  n.delete('invoice_id');
                  return n;
                })
              }
            >
              Clear source filter
            </Button>
          </p>
        )}
        {message && <p role="status">{message}</p>}
        {result.loading && <p role="status">Loading financial records…</p>}
        {result.error && (
          <p role="alert" className="financial-error">
            {result.error}
          </p>
        )}
        {kind === 'legacy' && !workspace.selectedId && (
          <p>Select or import a source dataset first.</p>
        )}
        {result.data && (
          <>
            <DataTable
              items={result.data.items}
              fields={fields}
              inspect={
                kind === 'legacy'
                  ? resource === 'lines'
                    ? setOriginalRow
                    : undefined
                  : ['accounts', 'periods', 'mappings'].includes(resource)
                    ? undefined
                    : (id) => select('record', id)
              }
            />
            <div className="financial-pagination">
              <span>
                {result.data.total} matching records · page {page}
              </span>
              <Button disabled={page === 1} onClick={() => setPage((p) => p - 1)}>
                Previous financial page
              </Button>
              <Button
                disabled={page * 25 >= result.data.total}
                onClick={() => setPage((p) => p + 1)}
              >
                Next financial page
              </Button>
            </div>
          </>
        )}
      </Panel>
      {params.get('record') && kind !== 'legacy' && (
        <RecordDetail
          key={`${resource}:${params.get('record')}`}
          resource={resource}
          id={params.get('record')!}
          refresh={result.refresh}
          close={() =>
            setParams((p) => {
              const n = new URLSearchParams(p);
              n.delete('record');
              return n;
            })
          }
        />
      )}
      {originalRow && workspace.selectedId && (
        <RecordDrawer
          snapshotId={workspace.selectedId}
          rowId={originalRow}
          onClose={() => setOriginalRow(undefined)}
        />
      )}
    </>
  );
}

export function Lineage() {
  const [params] = useSearchParams();
  const [input, setInput] = useState(params.get('record') ?? '');
  const [record, setRecord] = useState(input);
  const result = useApi<Row>(record ? `/finance/lineage/${encodeURIComponent(record)}` : null);
  return (
    <>
      <PageHeading
        title="Transaction lineage"
        description="Follow source rows, migrated invoices, events, receivable entries and journals. Large relationships are capped at 100 invoices and 1,000 records per category."
      />
      <form
        className="financial-form"
        onSubmit={(e) => {
          e.preventDefault();
          setRecord(input);
        }}
      >
        <label className="financial-field">
          Source or target record identifier
          <input value={input} onChange={(e) => setInput(e.target.value)} required />
        </label>
        <Button type="submit">Find related records</Button>
      </form>
      {result.loading && <p role="status">Loading related records…</p>}
      {result.error && <p role="alert">{result.error}</p>}
      {result.data &&
        ['invoices', 'legacy_rows', 'source_rows', 'events', 'ar_entries', 'journals'].map((k) => {
          const items = result.data![k] as Row[];
          return (
            <Panel title={label(k)} key={k}>
              <DataTable
                items={items}
                fields={
                  items.length
                    ? Object.keys(items[0]).filter((f) => !['payload', 'raw_values'].includes(f))
                    : []
                }
              />
              {items.slice(0, 30).map((r, i) => (
                <div className="financial-actions" key={i}>
                  {Boolean(r.id) && k === 'journals' && (
                    <Link to={`/systems/general-ledger?record=${r.id}`}>
                      Inspect journal {String(r.id)}
                    </Link>
                  )}
                  {Boolean(r.id) && k === 'ar_entries' && (
                    <Link to={`/systems/subledger?record=${r.id}`}>
                      Inspect AR entry {String(r.id)}
                    </Link>
                  )}
                  {Boolean(r.source_row_id) && (
                    <Link to={`/transactions?dataset=${r.snapshot_id}&row=${r.source_row_id}`}>
                      Open source dataset {String(r.snapshot_id).slice(0, 8)} · row{' '}
                      {String(r.row_ordinal)}
                    </Link>
                  )}
                </div>
              ))}
            </Panel>
          );
        })}
    </>
  );
}

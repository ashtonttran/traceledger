import { useState } from 'react';
import { Link } from 'react-router-dom';
import { api, useApi } from '../lib/api';
import type { Row, Results } from './FinancialTable';
import { label, value, DataTable } from './FinancialTable';
import { Button, Panel } from './ui';
import { RecordDrawer } from './RecordDrawer';

function MigrationReview({ run }: { run: string }) {
  const [page, setPage] = useState(1);
  const [selected, setSelected] = useState<Row>();
  const result = useApi<Results>(
    `/finance/migrations/${run}/records?disposition=QUARANTINED&page=${page}`,
    4000,
  );
  return (
    <section>
      <h3>Migration review records</h3>
      <p>
        Migration reasons are separate from the original source validation. Inspect the preserved
        workbook values below.
      </p>
      {result.loading && <p role="status">Loading migration review…</p>}
      {result.error && <p role="alert">{result.error}</p>}
      {result.data && (
        <>
          <DataTable
            items={result.data.items.map((r) => ({ ...r, id: r.source_row_id }))}
            fields={['source_row_id', 'sheet_name', 'row_ordinal', 'disposition', 'reasons']}
            inspect={(id) => setSelected(result.data!.items.find((r) => r.source_row_id === id))}
          />
          <div className="financial-pagination">
            <span>
              {result.data.total} review records · page {page}
            </span>
            <Button disabled={page === 1} onClick={() => setPage((p) => p - 1)}>
              Previous review page
            </Button>
            <Button disabled={page * 25 >= result.data.total} onClick={() => setPage((p) => p + 1)}>
              Next review page
            </Button>
          </div>
        </>
      )}
      {selected && (
        <RecordDrawer
          snapshotId={String(selected.snapshot_id)}
          rowId={String(selected.source_row_id)}
          onClose={() => setSelected(undefined)}
        />
      )}
    </section>
  );
}
export function RecordDetail({
  resource,
  id,
  close,
  refresh,
}: {
  resource: string;
  id: string;
  close: () => void;
  refresh: () => void;
}) {
  const detail = useApi<Row>(`/finance/${resource}/${id}`, 3000);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  async function command(path: string) {
    setError('');
    setBusy(true);
    try {
      await api(`/finance${path}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ posting_date: new Date().toLocaleDateString('en-CA') }),
      });
      detail.refresh();
      refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Operation failed');
    } finally {
      setBusy(false);
    }
  }
  const d = detail.data;
  return (
    <Panel title="Record details" action={<Button onClick={close}>Close details</Button>}>
      {detail.loading && <p role="status">Loading record…</p>}
      {detail.error && <p role="alert">{detail.error}</p>}
      {d && (
        <>
          <div className="financial-actions">
            {resource === 'orders' &&
              ['approve', 'fulfill', 'invoice', 'cancel'].map((a) => (
                <Button key={a} disabled={busy} onClick={() => void command(`/orders/${id}/${a}`)}>
                  {label(a)}
                </Button>
              ))}
            {resource === 'events' && ['FAILED', 'DEAD_LETTERED'].includes(String(d.status)) && (
              <Button disabled={busy} onClick={() => void command(`/events/${id}/retry`)}>
                Retry event
              </Button>
            )}
            {resource === 'migrations' && d.status === 'FAILED' && (
              <Button disabled={busy} onClick={() => void command(`/migrations/${id}/retry`)}>
                Retry migration
              </Button>
            )}
            <Link to={`/systems/lineage?record=${id}`}>Follow transaction lineage</Link>
            {Boolean(d.invoice_id) && (
              <Link to={`/systems/target?resource=invoices&record=${String(d.invoice_id)}`}>
                Open source invoice
              </Link>
            )}
            {Boolean(d.customer_id) && (
              <Link to={`/systems/subledger?customer_id=${String(d.customer_id)}`}>
                Customer transactions
              </Link>
            )}
            {resource === 'invoices' && (
              <Link to={`/systems/subledger?invoice_id=${id}`}>Invoice transactions</Link>
            )}
            {resource === 'customers' && (
              <Link to={`/systems/subledger?customer_id=${id}`}>Customer transaction history</Link>
            )}
            {Boolean(d.receipt_id) && (
              <Link to={`/systems/target?resource=receipts&record=${String(d.receipt_id)}`}>
                Source receipt
              </Link>
            )}
            {resource === 'journals' && Boolean(d.ar_entry_id) && (
              <Link to={`/systems/subledger?record=${String(d.ar_entry_id)}`}>AR entry</Link>
            )}
          </div>
          {error && (
            <p role="alert" className="financial-error">
              {error}
            </p>
          )}
          <dl className="financial-details">
            {Object.entries(d)
              .filter(([, v]) => !Array.isArray(v))
              .map(([k, v]) => (
                <div key={k}>
                  <dt>{label(k)}</dt>
                  <dd>{value(k, v)}</dd>
                </div>
              ))}
          </dl>
          {Object.entries(d)
            .filter(([k, v]) => Array.isArray(v) && k !== 'quarantine')
            .map(([k, v]) => {
              const items = v as Row[];
              return (
                <div key={k}>
                  <h3>{label(k)}</h3>
                  <DataTable items={items} fields={items.length ? Object.keys(items[0]) : []} />
                </div>
              );
            })}
          {resource === 'migrations' && <MigrationReview run={id} />}
        </>
      )}
    </Panel>
  );
}

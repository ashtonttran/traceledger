import { useEffect, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { useWorkspace } from '../context';
import { useApi } from '../lib/api';
import { count, money, reasonLabel } from '../lib/format';
import type { Page, Transaction } from '../lib/types';
import { RecordDrawer } from '../components/RecordDrawer';
import {
  Badge,
  Button,
  Empty,
  ErrorState,
  Icon,
  Loading,
  PageHeading,
  Pagination,
  Panel,
} from '../components/ui';
import { DatasetGate } from './Overview';

export function Transactions({ review = false }: { review?: boolean }) {
  const workspace = useWorkspace();
  const [params, setParams] = useSearchParams();
  const [q, setQ] = useState('');
  const [search, setSearch] = useState('');
  const [page, setPage] = useState(1);
  const [size, setSize] = useState(25);
  const [status, setStatus] = useState('ALL');
  const [rowId, setRowId] = useState<string>();
  const reason = review ? (params.get('reason') ?? '') : '';
  useEffect(() => {
    const timer = setTimeout(() => setSearch(q), 250);
    return () => clearTimeout(timer);
  }, [q]);
  useEffect(() => {
    setPage(1);
    setRowId(undefined);
  }, [workspace.selectedId, review, reason]);
  useEffect(() => {
    if (params.get('row')) setRowId(params.get('row')!);
  }, [params, workspace.selectedId]);
  const query = new URLSearchParams({
    page: String(page),
    page_size: String(size),
    q: search,
    disposition: review ? 'QUARANTINED' : status,
    reason,
  });
  const rows = useApi<Page<Transaction>>(
    workspace.selectedId ? `/datasets/${workspace.selectedId}/transactions?${query}` : null,
  );
  return (
    <>
      <PageHeading
        eyebrow={review ? 'exception inspection' : 'source records'}
        title={review ? 'Review queue' : 'Transactions'}
        description={
          review
            ? 'Problem rows stay visible, with their original values and the reason they were set aside.'
            : 'Search the original invoice lines. Each record links back to its exact sheet and row.'
        }
      />
      <DatasetGate>
        <Panel
          title={review ? 'Quarantined source records' : 'Original invoice lines'}
          subtitle={workspace.selected?.input_filename}
          action={
            <Badge tone={review ? 'amber' : 'neutral'}>
              {rows.data ? `${count(rows.data.total)} records` : 'Loading'}
            </Badge>
          }
        >
          <div className="table-toolbar">
            <label className="search-input">
              <Icon name="search" />
              <input
                aria-label="Search transactions"
                placeholder="Search invoice, product, customer, or country…"
                value={q}
                onChange={(event) => {
                  setQ(event.target.value);
                  setPage(1);
                }}
              />
            </label>
            {!review && (
              <label className="filter-label">
                Status
                <select
                  aria-label="Filter by status"
                  value={status}
                  onChange={(event) => {
                    setStatus(event.target.value);
                    setPage(1);
                  }}
                >
                  <option value="ALL">All records</option>
                  <option value="ACCEPTED">Accepted</option>
                  <option value="QUARANTINED">Needs review</option>
                  <option value="EXCLUDED">Excluded</option>
                </select>
              </label>
            )}
            <Button aria-label="Refresh transactions" onClick={rows.refresh}>
              <Icon name="refresh" />
            </Button>
          </div>
          {reason && (
            <div className="filter-chip">
              Reason: {reasonLabel[reason] ?? reason}
              <button
                aria-label="Clear reason filter"
                onClick={() => {
                  const next = new URLSearchParams(params);
                  next.delete('reason');
                  setParams(next);
                }}
              >
                <Icon name="close" size={14} />
              </button>
            </div>
          )}
          {rows.error && <ErrorState message={rows.error} retry={rows.refresh} />}
          {rows.loading && !rows.data ? (
            <Loading label="Searching source records" />
          ) : rows.data?.items.length ? (
            <>
              <div className="table-scroll">
                <table>
                  <thead>
                    <tr>
                      <th>Invoice / source</th>
                      <th>Product</th>
                      <th>Customer</th>
                      <th className="numeric">Qty</th>
                      <th className="numeric">Accepted amount</th>
                      <th>{review ? 'Review reason' : 'Status'}</th>
                      <th>
                        <span className="sr-only">Inspect</span>
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {rows.data.items.map((row) => (
                      <tr key={row.id}>
                        <td>
                          <strong className="mono invoice-id">
                            {row.invoice_number ?? 'Missing invoice'}
                          </strong>
                          <small>
                            {row.sheet_name} · row {row.row_ordinal}
                          </small>
                        </td>
                        <td>
                          <strong>{row.stock_code ?? 'Missing product'}</strong>
                          <small className="description-cell" title={row.description ?? undefined}>
                            {row.description ?? 'No description'}
                          </small>
                        </td>
                        <td>
                          {row.customer_id ?? <span className="muted">Unknown</span>}
                          <small>{row.country ?? 'No country'}</small>
                        </td>
                        <td className="numeric mono">{row.quantity ?? '—'}</td>
                        <td className="numeric mono">{money(row.amount_gbp)}</td>
                        <td>
                          {review ? (
                            <span className="reason-cell">
                              {row.reasons.map((value) => reasonLabel[value] ?? value).join(' · ')}
                            </span>
                          ) : (
                            <Badge
                              tone={
                                row.disposition === 'ACCEPTED'
                                  ? 'green'
                                  : row.disposition === 'QUARANTINED'
                                    ? 'amber'
                                    : 'neutral'
                              }
                            >
                              {row.disposition === 'ACCEPTED'
                                ? 'Accepted'
                                : row.disposition === 'QUARANTINED'
                                  ? 'Needs review'
                                  : 'Excluded'}
                            </Badge>
                          )}
                        </td>
                        <td>
                          <Button
                            tone="quiet"
                            aria-label={`Inspect source row ${row.selection_ordinal}`}
                            onClick={() => setRowId(row.id)}
                          >
                            <Icon name="chevron" size={16} />
                          </Button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <Pagination
                page={page}
                size={size}
                total={rows.data.total}
                onPage={setPage}
                onSize={(value) => {
                  setSize(value);
                  setPage(1);
                }}
              />
            </>
          ) : (
            !rows.error && (
              <Empty title="No matching records">
                Try a different search or clear the filters. Only records from the selected snapshot
                are shown.
              </Empty>
            )
          )}
          <div className="panel-footnote">
            Amounts are shown for accepted lines only. A review row isn’t treated as a posted
            transaction. Legitimate repeated source lines are retained.
          </div>
        </Panel>
      </DatasetGate>
      {rowId && workspace.selectedId && (
        <RecordDrawer
          snapshotId={workspace.selectedId}
          rowId={rowId}
          onClose={() => setRowId(undefined)}
        />
      )}
    </>
  );
}

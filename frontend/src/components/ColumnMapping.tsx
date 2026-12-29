import { useState } from 'react';
import { api, useApi } from '../lib/api';
import type { ImportJob } from '../lib/types';
import { Button, ErrorState, Loading } from './ui';

type Mapping = Record<string, Record<string, string | null>>;
type Sample = {
  row_ordinal: number;
  original: Record<string, { value: unknown }>;
  normalized: Record<string, unknown> | null;
  errors: string[];
  flags: string[];
};
type Preview = {
  fields: { name: string; label: string; required: boolean }[];
  column_mapping: Mapping;
  mapping_digest: string;
  mapping_errors: string[];
  sheets: { name: string; columns: string[]; rows: Sample[] }[];
};

export function ColumnMapping({
  id,
  confirmed,
}: {
  id: string;
  confirmed: (job: ImportJob) => void;
}) {
  const query = useApi<Preview>(`/imports/${id}/preview`);
  const [edited, setEdited] = useState<Preview>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const preview = edited ?? query.data;
  async function change(sheet: string, field: string, value: string) {
    if (!preview) return;
    setBusy(true);
    setError('');
    try {
      setEdited(
        await api<Preview>(`/imports/${id}/preview`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            column_mapping: {
              ...preview.column_mapping,
              [sheet]: { ...preview.column_mapping[sheet], [field]: value || null },
            },
          }),
        }),
      );
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Unable to update preview');
    } finally {
      setBusy(false);
    }
  }
  async function confirm() {
    if (!preview) return;
    setBusy(true);
    setError('');
    try {
      confirmed(
        await api<ImportJob>(`/imports/${id}/confirm`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            column_mapping: preview.column_mapping,
            mapping_digest: preview.mapping_digest,
          }),
        }),
      );
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Unable to confirm import');
    } finally {
      setBusy(false);
    }
  }
  return (
    <section aria-label="Column mapping and dataset preview">
      <h3>Check columns before importing</h3>
      <p>
        The file is saved, but ingestion has not started. Map each required field and review the
        first ten data records from each sheet. Unused source columns are kept in the original
        record.
      </p>
      <p>
        Unit prices are GBP per unit, using a decimal point and no currency symbol or thousands
        separator. Dates must be ISO dates/times without a timezone (for example
        2026-12-28T12:00:00), or native Excel dates. Ambiguous values go to review; no date,
        currency, or total-to-price conversion is guessed.
      </p>
      {query.loading && !preview && <Loading label="Preparing column preview" />}
      {query.error && <ErrorState message={query.error} retry={query.refresh} />}
      {error && (
        <p role="alert" className="form-error">
          {error}
        </p>
      )}
      {preview && (
        <>
          {!!preview.mapping_errors.length && (
            <div role="alert">
              <h4>Mappings need attention</h4>
              <ul>
                {preview.mapping_errors.map((message) => (
                  <li key={message}>{message}</li>
                ))}
              </ul>
            </div>
          )}
          {preview.sheets.map((sheet) => (
            <section key={sheet.name}>
              <h3>{sheet.name}</h3>
              <div className="financial-form">
                {preview.fields.map((field) => (
                  <label className="financial-field" key={field.name}>
                    {field.label} ({field.required ? 'required' : 'optional'})
                    <select
                      aria-label={`${sheet.name}: ${field.label}`}
                      disabled={busy}
                      value={preview.column_mapping[sheet.name][field.name] ?? ''}
                      onChange={(event) => void change(sheet.name, field.name, event.target.value)}
                    >
                      <option value="">
                        {field.required ? 'Choose a source column' : 'Leave unmapped'}
                      </option>
                      {sheet.columns.map((name) => (
                        <option
                          key={name}
                          value={name}
                          disabled={Object.entries(preview.column_mapping[sheet.name]).some(
                            ([key, source]) => key !== field.name && source === name,
                          )}
                        >
                          {name}
                        </option>
                      ))}
                    </select>
                  </label>
                ))}
              </div>
              <p>
                Ignored for normalization:{' '}
                {sheet.columns
                  .filter(
                    (name) => !Object.values(preview.column_mapping[sheet.name]).includes(name),
                  )
                  .join(', ') || 'none'}
                . Original values are retained.
              </p>
              <div className="table-scroll">
                <table>
                  <caption>Original columns and first ten source records · {sheet.name}</caption>
                  <thead>
                    <tr>
                      <th scope="col">Source record</th>
                      {sheet.columns.map((name) => (
                        <th scope="col" key={name}>
                          {name}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {sheet.rows.map((row) => (
                      <tr key={row.row_ordinal}>
                        <td>{row.row_ordinal}</td>
                        {sheet.columns.map((name) => (
                          <td key={name}>{String(row.original[name]?.value ?? '')}</td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <div className="table-scroll">
                <table>
                  <caption>Normalized preview and validation · {sheet.name}</caption>
                  <thead>
                    <tr>
                      {[
                        'Source record',
                        'Invoice ID',
                        'Product Code',
                        'Quantity',
                        'Unit Price (GBP)',
                        'Amount (GBP)',
                        'Transaction Date',
                        'Validation',
                      ].map((title) => (
                        <th scope="col" key={title}>
                          {title}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {sheet.rows.map((row) => (
                      <tr key={row.row_ordinal}>
                        <td>{row.row_ordinal}</td>
                        {[
                          'invoice_number',
                          'stock_code',
                          'quantity',
                          'unit_price',
                          'amount_gbp',
                          'invoice_at',
                        ].map((key) => (
                          <td key={key}>{String(row.normalized?.[key] ?? '—')}</td>
                        ))}
                        <td>
                          {row.errors.length ? `For review: ${row.errors.join(', ')}` : 'Valid'}
                          {row.flags.length ? ` · Flags: ${row.flags.join(', ')}` : ''}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          ))}
          <p>
            Only a sample is shown. Every selected row is checked during import. Invalid records are
            preserved in the review queue.
          </p>
          <Button
            tone="primary"
            disabled={busy || !!preview.mapping_errors.length}
            onClick={() => void confirm()}
          >
            Confirm import
          </Button>
          {busy && <p role="status">Checking the selected mapping…</p>}
        </>
      )}
    </section>
  );
}

import { Link } from 'react-router-dom';
import { useWorkspace } from '../context';
import { useApi } from '../lib/api';
import { count, money, reasonLabel } from '../lib/format';
import type { Validation as ValidationResult } from '../lib/types';
import { Badge, ErrorState, Icon, Loading, PageHeading, Panel } from '../components/ui';
import { DatasetGate } from './Overview';

export function Validation() {
  const { selectedId, selected } = useWorkspace();
  const query = useApi<ValidationResult>(selectedId ? `/datasets/${selectedId}/validation` : null);
  const result = query.data;
  return (
    <>
      <PageHeading
        eyebrow="data quality"
        title="Validation, with a paper trail."
        description="See which source rows passed, which need review, and why. No records quietly disappear."
      />
      <DatasetGate>
        {query.error ? (
          <ErrorState message={query.error} retry={query.refresh} />
        ) : !result ? (
          <Loading label="Loading validation results" />
        ) : (
          <>
            <div className={`balance-banner ${result.counts_balance ? '' : 'warning'}`}>
              <span className="balance-icon">
                <Icon name={result.counts_balance ? 'shield' : 'alert'} size={26} />
              </span>
              <div>
                <h2>
                  {result.counts_balance
                    ? 'Every selected row is accounted for'
                    : 'Population totals need attention'}
                </h2>
                <p>
                  {count(result.source_count)} source rows = {count(result.accepted_count)} accepted
                  + {count(result.quarantined_count)} in review + {count(result.excluded_count)}{' '}
                  excluded
                </p>
              </div>
              <Badge tone={result.counts_balance ? 'green' : 'red'}>
                {result.counts_balance ? 'Counts balance' : 'Mismatch'}
              </Badge>
            </div>
            <div className="validation-grid">
              <Panel
                title="Why rows need review"
                subtitle="A row can have more than one reason."
                action={
                  <Link className="text-link" to={`/quarantine?dataset=${selectedId}`}>
                    Open review queue
                    <Icon name="arrow" size={15} />
                  </Link>
                }
              >
                {result.reasons.length ? (
                  <div className="reason-list">
                    {result.reasons.map((item) => (
                      <Link
                        to={`/quarantine?dataset=${selectedId}&reason=${encodeURIComponent(item.reason)}`}
                        className="reason-item"
                        key={item.reason}
                      >
                        <span className="reason-marker">
                          <Icon name="alert" size={16} />
                        </span>
                        <div>
                          <strong>{reasonLabel[item.reason] ?? item.reason}</strong>
                          <small className="mono">{item.reason}</small>
                          <div className="reason-track">
                            <span
                              style={{ width: `${(item.count / result.quarantined_count) * 100}%` }}
                            />
                          </div>
                        </div>
                        <strong className="reason-count">{count(item.count)}</strong>
                        <Icon name="chevron" size={14} />
                      </Link>
                    ))}
                  </div>
                ) : (
                  <div className="small-empty">No quarantined rows in this snapshot.</div>
                )}
              </Panel>
              <Panel
                title="Accepted population"
                subtitle="Source validation only, before any business migration."
              >
                <dl className="summary-list">
                  <div>
                    <dt>Accepted source amount</dt>
                    <dd className="mono">{money(selected?.amount_gbp)}</dd>
                  </div>
                  <div>
                    <dt>Accepted invoice numbers</dt>
                    <dd>{count(selected?.manifest.accepted_unique_invoices ?? 0)}</dd>
                  </div>
                  <div>
                    <dt>Accepted rows with unknown customer</dt>
                    <dd>{count(selected?.unknown_customer_lines ?? 0)}</dd>
                  </div>
                  <div>
                    <dt>Rule version</dt>
                    <dd className="mono">{selected?.rules_version}</dd>
                  </div>
                </dl>
                <div className="detail-note inset">
                  <Icon name="link" />
                  <p>
                    Unclear cancellations and negative quantities are kept for review. No original
                    sale, credit, or payment is invented.
                  </p>
                </div>
              </Panel>
            </div>
            <Panel
              title="Source quality flags"
              subtitle="Observed across the selected original rows. Flags can overlap and don’t all cause quarantine."
              className="spaced-panel"
            >
              <div className="flag-grid">
                {Object.entries(result.profile).map(([name, value]) => (
                  <div className="flag-card" key={name}>
                    <strong>{count(value)}</strong>
                    <span>{reasonLabel[name] ?? name}</span>
                    <small>
                      {name === 'repeated_line_occurrences_beyond_first'
                        ? 'Preserved, not deduplicated'
                        : 'Original source observation'}
                    </small>
                  </div>
                ))}
              </div>
            </Panel>
          </>
        )}
      </DatasetGate>
    </>
  );
}

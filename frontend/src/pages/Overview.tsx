import { Link } from 'react-router-dom';
import { useWorkspace } from '../context';
import { useApi } from '../lib/api';
import { count, dateTime, money, shortId } from '../lib/format';
import type { ImportJob, Page } from '../lib/types';
import {
  Badge,
  Button,
  Empty,
  ErrorState,
  Icon,
  Loading,
  OriginBadge,
  PageHeading,
  Panel,
} from '../components/ui';

export function DatasetGate({ children }: { children: React.ReactNode }) {
  const workspace = useWorkspace();
  if (workspace.error) return <ErrorState message={workspace.error} retry={workspace.refresh} />;
  if (workspace.loading && !workspace.selected)
    return <Loading label="Loading the selected dataset" />;
  if (!workspace.selected)
    return (
      <Empty
        title="Your first dataset starts here"
        action={
          <Button tone="primary" onClick={() => workspace.openImport()}>
            <Icon name="upload" />
            Import a dataset
          </Button>
        }
      >
        Bring in the public workbook or a labeled sample to see its rows, quality checks, and source
        details.
      </Empty>
    );
  return <>{children}</>;
}

export function SystemChecks() {
  const { system, systemError, refreshSystem } = useWorkspace();
  const checks = [
    { label: 'Application API', value: system?.api, icon: 'pulse', detail: 'FastAPI connection' },
    {
      label: 'PostgreSQL',
      value: system?.database,
      icon: 'database',
      detail:
        system?.database_latency_ms == null
          ? 'Connection check'
          : `${system.database_latency_ms} ms measured round trip`,
    },
    {
      label: 'Import worker',
      value: system?.worker,
      icon: 'layers',
      detail: system?.worker_last_seen
        ? `Last seen ${dateTime(system.worker_last_seen)}`
        : 'Waiting for a heartbeat',
    },
    {
      label: 'Database schema',
      value:
        system && system.schema_revision === system.expected_schema_revision
          ? 'online'
          : system
            ? 'outdated'
            : undefined,
      icon: 'shield',
      detail: system?.schema_revision ? `Revision ${system.schema_revision}` : 'Checking version',
    },
  ];
  return (
    <Panel
      title="System health"
      subtitle="Live checks from your local environment"
      action={
        <Button tone="quiet" aria-label="Refresh system health" onClick={refreshSystem}>
          <Icon name="refresh" />
        </Button>
      }
    >
      {systemError ? (
        <ErrorState message={systemError} retry={refreshSystem} />
      ) : (
        <div className="system-list">
          {checks.map((item) => (
            <div className="system-item" key={item.label}>
              <span className="system-icon">
                <Icon name={item.icon} />
              </span>
              <div>
                <strong>{item.label}</strong>
                <small>{item.detail}</small>
              </div>
              {item.value ? (
                <Badge tone={item.value === 'online' ? 'green' : 'amber'}>
                  {item.value === 'online' ? 'Connected' : item.value}
                </Badge>
              ) : (
                <span className="muted">Checking…</span>
              )}
            </div>
          ))}
        </div>
      )}
      {system && (
        <div className="panel-footnote">
          Checked {dateTime(system.checked_at)} · refreshes every 10 seconds
        </div>
      )}
    </Panel>
  );
}

export function Overview() {
  const workspace = useWorkspace();
  const { selected: dataset } = workspace;
  const jobs = useApi<Page<ImportJob>>('/imports?page_size=4', 3000);
  const total = dataset?.source_count ?? 0;
  const accepted = dataset?.accepted_count ?? 0;
  const review = dataset?.quarantined_count ?? 0;
  return (
    <>
      <PageHeading
        eyebrow="source assurance"
        title="A clear view of your source data."
        description="Know what came in, what checks out, and what needs a closer look."
        action={
          <Button tone="primary" onClick={() => workspace.openImport()}>
            <Icon name="upload" />
            Import dataset
          </Button>
        }
      />
      <DatasetGate>
        {dataset && (
          <>
            <div className="snapshot-strip">
              <div>
                <span className="snapshot-mark">
                  <Icon name="file" />
                </span>
                <strong>{dataset.input_filename}</strong>
                <OriginBadge origin={dataset.origin} />
              </div>
              <span className="snapshot-id">
                <Icon name="lock" size={14} />
                Locked snapshot <code>{shortId(dataset.id)}</code>
              </span>
            </div>
            <div className="metric-grid">
              {[
                {
                  label: 'Source rows',
                  value: total,
                  text: 'Original invoice lines selected',
                  icon: 'rows',
                  tone: '',
                },
                {
                  label: 'Accepted lines',
                  value: accepted,
                  text: 'Passed source validation',
                  icon: 'check',
                  tone: 'green',
                },
                {
                  label: 'Needs review',
                  value: review,
                  text: 'Preserved with a clear reason',
                  icon: 'alert',
                  tone: 'amber',
                },
                {
                  label: 'Unique invoices',
                  value: dataset.manifest.accepted_unique_invoices,
                  text: 'Distinct accepted invoice numbers',
                  icon: 'file',
                  tone: '',
                },
              ].map((metric) => (
                <div className={`metric-card ${metric.tone}`} key={metric.label}>
                  <div>
                    <span>{metric.label}</span>
                    <Icon name={metric.icon} />
                  </div>
                  <strong>{count(metric.value)}</strong>
                  <p>{metric.text}</p>
                </div>
              ))}
            </div>
            <div className="overview-grid">
              <Panel
                title="Population accounted for"
                subtitle="Every selected source row has a place."
                action={
                  <Badge
                    tone={
                      dataset.source_count === accepted + review + dataset.excluded_count
                        ? 'green'
                        : 'red'
                    }
                  >
                    {dataset.source_count === accepted + review + dataset.excluded_count
                      ? 'Counts balance'
                      : 'Check totals'}
                  </Badge>
                }
              >
                <div className="quality-content">
                  <div className="quality-headline">
                    <strong>
                      {total ? ((accepted / total) * 100).toFixed(1) : '0.0'}
                      <span>%</span>
                    </strong>
                    <div>
                      <b>accepted at source</b>
                      <p>Validation checks only. Not a migration or financial control result.</p>
                    </div>
                  </div>
                  <div
                    className="population-bar"
                    role="img"
                    aria-label={`${count(accepted)} accepted, ${count(review)} need review, ${count(dataset.excluded_count)} excluded`}
                  >
                    <span className="accepted" style={{ width: `${(accepted / total) * 100}%` }} />
                    <span className="review" style={{ width: `${(review / total) * 100}%` }} />
                    <span
                      className="excluded"
                      style={{ width: `${(dataset.excluded_count / total) * 100}%` }}
                    />
                  </div>
                  <div className="population-legend">
                    <div>
                      <i className="green-dot" />
                      <span>Accepted</span>
                      <strong>{count(accepted)}</strong>
                    </div>
                    <div>
                      <i className="amber-dot" />
                      <span>Needs review</span>
                      <strong>{count(review)}</strong>
                    </div>
                    <div>
                      <i className="gray-dot" />
                      <span>Excluded</span>
                      <strong>{count(dataset.excluded_count)}</strong>
                    </div>
                  </div>
                  <div className="amount-summary">
                    <span>
                      Accepted source amount<strong>{money(dataset.amount_gbp)}</strong>
                    </span>
                    <Link to={`/validation?dataset=${dataset.id}`} className="text-link">
                      Explore validation
                      <Icon name="arrow" size={15} />
                    </Link>
                  </div>
                </div>
              </Panel>
              <SystemChecks />
            </div>
          </>
        )}
      </DatasetGate>
      {!dataset && (
        <div className="system-empty">
          <SystemChecks />
        </div>
      )}
      <div className="overview-bottom">
        <Panel
          title="Dataset library"
          subtitle="Saved, locked snapshots of original data"
          action={
            <Link className="text-link" to="/datasets">
              View all
              <Icon name="arrow" size={15} />
            </Link>
          }
        >
          <div className="dataset-cards">
            {workspace.datasets.slice(0, 4).map((item) => (
              <Link className="dataset-card" key={item.id} to={`/transactions?dataset=${item.id}`}>
                <span className="file-icon">
                  <Icon name="file" />
                </span>
                <div>
                  <strong>{item.input_filename}</strong>
                  <p>
                    {count(item.source_count)} source rows · {dateTime(item.created_at)}
                  </p>
                </div>
                <OriginBadge origin={item.origin} />
                <Icon name="chevron" size={16} />
              </Link>
            ))}
          </div>
          {!workspace.datasets.length && !workspace.loading && (
            <div className="small-empty">No saved datasets yet.</div>
          )}
        </Panel>
        <Panel title="Recent imports" subtitle="Real activity from the dashboard">
          {jobs.error ? (
            <ErrorState message={jobs.error} retry={jobs.refresh} />
          ) : jobs.loading && !jobs.data ? (
            <Loading />
          ) : jobs.data?.items.length ? (
            <div className="recent-imports">
              {jobs.data.items.map((job) => (
                <button key={job.id} onClick={() => workspace.openImport(job.id)}>
                  <span className={`activity-dot ${job.status.toLowerCase()}`} />
                  <div>
                    <strong>{job.filename}</strong>
                    <small>{dateTime(job.created_at)}</small>
                  </div>
                  <Badge
                    tone={
                      job.status === 'SUCCEEDED'
                        ? 'green'
                        : job.status === 'FAILED'
                          ? 'red'
                          : 'amber'
                    }
                  >
                    {job.status === 'SUCCEEDED' ? 'Complete' : job.status.toLowerCase()}
                  </Badge>
                </button>
              ))}
            </div>
          ) : (
            <div className="small-empty">
              <Icon name="clock" />
              <p>
                No dashboard imports yet.
                <small>Command-line snapshots still appear in the dataset library.</small>
              </p>
            </div>
          )}
        </Panel>
      </div>
      <div className="workspace-note">
        <Icon name="shield" size={16} />
        <span>
          Source data workspace · public and labeled synthetic data only. Downstream sales,
          payments, and accounting workflows aren’t included yet.
        </span>
      </div>
    </>
  );
}

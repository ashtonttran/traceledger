import { useRef, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { api, useApi } from '../lib/api';
import { Badge, Button, Drawer, Panel } from './ui';

type Data = Record<string, unknown>;
type Finding = {
  id: string;
  title: string;
  status: string;
  category: string;
  severity: string;
  expected: unknown;
  actual: unknown;
  suspected_location: string;
  case_id: string | null;
  source_run_id: string | null;
  first_investigation_id: string;
  requirement_snapshot: unknown;
  entities: unknown;
  policy_snapshot: unknown;
  history: Data[];
  retests: Data[];
  occurrences: Data[];
};
type Check = {
  key: string;
  code: string;
  status: string;
  entity: string;
  note: string;
  expected: unknown;
  actual: unknown;
};
type Observation = {
  id: string;
  status: string;
  source_run_id: string | null;
  error_message: string | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  findings: Finding[];
  report: null | {
    outcome: string;
    suspected_location: string;
    earliest_check: string | null;
    explanation: string;
    timing_notice: string;
    captured_at?: string;
    login?: string;
    insufficient_checks: string[];
    checks: Check[];
    trace: Record<string, unknown>;
    sql_evidence: Data[];
    original_evidence: { id: string; kind: string; ordinal: number }[];
  };
};
type Rule = {
  code: string;
  severity: string;
  category: string;
  description: string;
  version: number;
};
const pretty = (value: unknown) => JSON.stringify(value, null, 2) ?? 'not available';
const words = (value: string) => value.replaceAll('_', ' ').toLowerCase();

function RiskRow({ rule, refresh }: { rule: Rule; refresh: () => void }) {
  const [severity, setSeverity] = useState(rule.severity);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  async function save() {
    setBusy(true);
    setError('');
    try {
      await api(`/assurance/risk-rules/${rule.code}`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ severity, category: rule.category }),
      });
      refresh();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Rule update failed');
    } finally {
      setBusy(false);
    }
  }
  return (
    <tr>
      <td>
        {rule.code}
        <p>{rule.description}</p>
      </td>
      <td>{words(rule.category)}</td>
      <td>
        <select
          aria-label={`${rule.code} severity`}
          value={severity}
          onChange={(e) => setSeverity(e.target.value)}
        >
          {['LOW', 'MEDIUM', 'HIGH', 'CRITICAL'].map((item) => (
            <option key={item}>{item}</option>
          ))}
        </select>
      </td>
      <td>
        version {rule.version}
        <Button disabled={busy} onClick={() => void save()}>
          Save {rule.code} rule
        </Button>
        {error && <p role="alert">{error}</p>}
      </td>
    </tr>
  );
}

export function AssuranceWorkflow({ showPanel }: { showPanel: boolean }) {
  const [params, setParams] = useSearchParams();
  const [mode, setMode] = useState<'reconcile' | 'rules' | null>(null);
  const [anchor, setAnchor] = useState('');
  const [snapshot, setSnapshot] = useState('');
  const [note, setNote] = useState('');
  const [q, setQ] = useState('');
  const [status, setStatus] = useState('');
  const [page, setPage] = useState(1);
  const [category, setCategory] = useState('invoices');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const retestKey = useRef<string | null>(null);
  const investigationId = params.get('investigation');
  const findingId = params.get('finding');
  const observation = useApi<Observation>(
    investigationId && !findingId ? `/assurance/investigations/${investigationId}` : null,
    1500,
  );
  const finding = useApi<Finding>(findingId ? `/assurance/findings/${findingId}` : null, 1500);
  const listing = useApi<{ items: Finding[]; total: number }>(
    showPanel
      ? `/assurance/findings?q=${encodeURIComponent(q)}&status=${status}&page=${page}`
      : null,
    3000,
  );
  const policies = useApi<Rule[]>(mode === 'rules' ? '/assurance/risk-rules' : null);
  function go(key: string, value: string) {
    setError('');
    setMode(null);
    setParams((previous) => {
      const next = new URLSearchParams(previous);
      for (const name of ['run', 'case', 'investigation', 'finding']) next.delete(name);
      next.set(key, value);
      return next;
    });
  }
  function close(key: string) {
    setError('');
    setParams((previous) => {
      const next = new URLSearchParams(previous);
      next.delete(key);
      return next;
    });
  }
  async function reconcile() {
    setBusy(true);
    setError('');
    try {
      const result = await api<{ id: string }>('/assurance/investigations', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          anchor,
          snapshot_id: snapshot || null,
          idempotency_key: crypto.randomUUID(),
        }),
      });
      go('investigation', result.id);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Reconciliation could not start');
    } finally {
      setBusy(false);
    }
  }
  async function act(action: 'ready' | 'retest') {
    if (!finding.data) return;
    setBusy(true);
    setError('');
    try {
      if (action === 'retest') retestKey.current ??= crypto.randomUUID();
      const result = await api<{ run_id?: string; investigation_id?: string }>(
        `/assurance/findings/${finding.data.id}/${action}`,
        {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            note,
            ...(action === 'retest' ? { idempotency_key: retestKey.current } : {}),
          }),
        },
      );
      if (result.run_id) {
        retestKey.current = null;
        go('run', result.run_id);
      } else if (result.investigation_id) {
        retestKey.current = null;
        go('investigation', result.investigation_id);
      } else {
        finding.refresh();
        listing.refresh();
      }
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Finding action failed');
    } finally {
      setBusy(false);
    }
  }
  const record = observation.data;
  const report = record?.report;
  const selectedRows = report?.trace[category];
  return (
    <>
      {showPanel && (
        <Panel
          title="Investigations and defects"
          subtitle="Run a test, inspect its failure, trace the evidence, document the issue, and retest. Resolution requires a successful linked retest."
        >
          <div className="financial-form">
            <label className="financial-field">
              Search findings
              <input
                aria-label="Search findings"
                value={q}
                onChange={(e) => {
                  setQ(e.target.value);
                  setPage(1);
                }}
              />
            </label>
            <label className="financial-field">
              Finding status
              <select
                aria-label="Finding status"
                value={status}
                onChange={(e) => {
                  setStatus(e.target.value);
                  setPage(1);
                }}
              >
                <option value="">All</option>
                {['OPEN', 'READY_FOR_RETEST', 'RESOLVED'].map((s) => (
                  <option key={s} value={s}>
                    {words(s)}
                  </option>
                ))}
              </select>
            </label>
            <Button
              onClick={() => {
                setMode('reconcile');
                setError('');
              }}
            >
              Reconcile a transaction
            </Button>
            <Button onClick={() => setMode('rules')}>Risk severity rules</Button>
          </div>
          {listing.loading && !listing.data && <p role="status">Loading findings…</p>}
          {listing.error && <p role="alert">{listing.error}</p>}
          {listing.data && (
            <>
              <div className="table-scroll">
                <table>
                  <caption className="sr-only">Recorded findings</caption>
                  <thead>
                    <tr>
                      {['Defect', 'Finding', 'Risk category', 'Severity', 'Status', 'Action'].map(
                        (name) => (
                          <th scope="col" key={name}>
                            {name}
                          </th>
                        ),
                      )}
                    </tr>
                  </thead>
                  <tbody>
                    {listing.data.items.map((f) => (
                      <tr key={f.id}>
                        <td>DEF-{f.id.slice(0, 8)}</td>
                        <td>{f.title}</td>
                        <td>{words(f.category)}</td>
                        <td>{f.severity}</td>
                        <td>{words(f.status)}</td>
                        <td>
                          <Button
                            onClick={() => {
                              setNote('');
                              go('finding', f.id);
                            }}
                          >
                            Inspect defect
                          </Button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              {!listing.data.items.length && <p>No recorded findings match these filters.</p>}
              <div className="financial-pagination">
                <span>
                  {listing.data.total} findings · page {page}
                </span>
                <Button disabled={page === 1} onClick={() => setPage((p) => p - 1)}>
                  Previous findings page
                </Button>
                <Button
                  disabled={page * 25 >= listing.data.total}
                  onClick={() => setPage((p) => p + 1)}
                >
                  Next findings page
                </Button>
              </div>
            </>
          )}
        </Panel>
      )}
      {mode === 'reconcile' && (
        <Drawer title="Reconcile a transaction" onClose={() => setMode(null)}>
          <form
            className="financial-form"
            onSubmit={(e) => {
              e.preventDefault();
              void reconcile();
            }}
          >
            <p>
              Read-only checks for an existing source, order, invoice, receipt, event, AR entry, or
              journal identifier. In-flight processing or limited evidence stays inconclusive.
            </p>
            <label className="financial-field">
              Transaction identifier
              <input
                aria-label="Transaction identifier"
                required
                maxLength={64}
                value={anchor}
                onChange={(e) => setAnchor(e.target.value)}
              />
            </label>
            <label className="financial-field">
              Source snapshot (optional)
              <input
                aria-label="Source snapshot (optional)"
                maxLength={64}
                value={snapshot}
                onChange={(e) => setSnapshot(e.target.value)}
              />
            </label>
            <Button type="submit" tone="primary" disabled={busy}>
              Start reconciliation
            </Button>
          </form>
          {error && <p role="alert">{error}</p>}
        </Drawer>
      )}
      {mode === 'rules' && (
        <Drawer title="Risk severity rules" onClose={() => setMode(null)}>
          <p>
            Rules classify observed failures. No numerical risk score is calculated. Existing
            defects retain the rule version and severity captured when they were opened.
          </p>
          {policies.error && <p role="alert">{policies.error}</p>}
          <div className="table-scroll">
            <table>
              <caption>Predefined, configurable severity rules</caption>
              <thead>
                <tr>
                  <th scope="col">Rule</th>
                  <th scope="col">Category</th>
                  <th scope="col">Severity</th>
                  <th scope="col">Version and action</th>
                </tr>
              </thead>
              <tbody>
                {policies.data?.map((rule) => (
                  <RiskRow key={rule.code} rule={rule} refresh={policies.refresh} />
                ))}
              </tbody>
            </table>
          </div>
        </Drawer>
      )}
      {investigationId && !findingId && (
        <Drawer title="Investigation details" onClose={() => close('investigation')}>
          {observation.loading && !record && <p role="status">Loading investigation…</p>}
          {observation.error && <p role="alert">{observation.error}</p>}
          {record && (
            <>
              <Badge>{record.status}</Badge>
              <p>
                Started: {record.started_at ?? 'not started'} · Finished:{' '}
                {record.finished_at ?? 'not finished'}
              </p>
              {record.status === 'PENDING' && <p role="status">Waiting for the assurance worker</p>}
              {record.status === 'RUNNING' && (
                <p role="status">Collecting read-only evidence and checking connected records</p>
              )}
              {record.error_message && <p role="alert">{record.error_message}</p>}
              {record.source_run_id && (
                <Button onClick={() => go('run', record.source_run_id!)}>
                  Inspect original failure
                </Button>
              )}
            </>
          )}
          {report && (
            <>
              <h3>Suspected failure location</h3>
              <Badge>{report.outcome}</Badge>
              <p>{words(report.suspected_location)}</p>
              <p>{report.explanation}</p>
              <p>Earliest observed failed check: {report.earliest_check ?? 'none'}</p>
              <p>{report.timing_notice}</p>
              <p>
                Observed: {report.captured_at ?? 'unavailable'} · Read-only login:{' '}
                {report.login ?? 'unavailable'}
              </p>
              {!!report.insufficient_checks.length && (
                <p>Insufficient evidence: {report.insufficient_checks.join(', ')}</p>
              )}
              <h3>Confirmed observations and comparisons</h3>
              <ol className="uat-steps">
                {report.checks.map((check) => (
                  <li key={check.key}>
                    <details open={check.status === 'FAILED'}>
                      <summary>
                        <Badge>{check.status}</Badge> {check.code} · {check.entity}
                      </summary>
                      <p>{check.note}</p>
                      <div className="financial-details">
                        <div>
                          <h4>Expected</h4>
                          <pre>{pretty(check.expected)}</pre>
                        </div>
                        <div>
                          <h4>Actual</h4>
                          <pre>{pretty(check.actual)}</pre>
                        </div>
                      </div>
                    </details>
                  </li>
                ))}
              </ol>
              <h3>Transaction trace</h3>
              <p>
                Related records are grouped by system and preserve their source, event, correlation,
                and posting identifiers.
              </p>
              <label className="financial-field">
                Trace stage
                <select
                  aria-label="Trace stage"
                  value={category}
                  onChange={(e) => setCategory(e.target.value)}
                >
                  {Object.keys(report.trace)
                    .filter((key) => Array.isArray(report.trace[key]))
                    .map((key) => (
                      <option key={key} value={key}>
                        {words(key)}
                      </option>
                    ))}
                </select>
              </label>
              {Array.isArray(selectedRows) && (
                <>
                  <p>{selectedRows.length} observed records</p>
                  {selectedRows.slice(0, 100).map((row: Data, index) => (
                    <details key={String(row.id ?? row.source_row_id ?? index)}>
                      <summary>
                        {String(row.id ?? row.source_row_id ?? index + 1)} ·{' '}
                        {String(row.status ?? row.posting_status ?? row.disposition ?? 'observed')}
                      </summary>
                      <pre>{pretty(row)}</pre>
                      {Boolean(row.id) && (
                        <Link to={`/systems/lineage?record=${encodeURIComponent(String(row.id))}`}>
                          Follow existing transaction lineage
                        </Link>
                      )}
                      {Boolean(row.source_row_id && row.snapshot_id) && (
                        <Link
                          to={`/transactions?dataset=${row.snapshot_id}&row=${row.source_row_id}`}
                        >
                          Inspect original source record
                        </Link>
                      )}
                    </details>
                  ))}
                  {selectedRows.length > 100 && (
                    <p>
                      The first 100 records are displayed. The saved SQL evidence retains the
                      bounded observation.
                    </p>
                  )}
                </>
              )}
              <details>
                <summary>Supporting SQL evidence</summary>
                {report.sql_evidence.map((query, index) => (
                  <section key={index}>
                    <h4>{String(query.template)}</h4>
                    <pre>{String(query.sql)}</pre>
                    <h4>Bound parameters</h4>
                    <pre>{pretty(query.parameters)}</pre>
                    <h4>Observed rows</h4>
                    <pre>{pretty(query.rows)}</pre>
                  </section>
                ))}
              </details>
              {report.original_evidence
                .filter((e) => e.kind === 'SCREENSHOT')
                .map((e) => (
                  <figure key={e.id}>
                    <img
                      className="uat-screenshot"
                      src={`/api/v1/uat/evidence/${e.id}`}
                      alt={`Original browser failure at step ${e.ordinal}`}
                    />
                    <figcaption>Original saved browser evidence</figcaption>
                  </figure>
                ))}
              <h3>Generated defects</h3>
              {record!.findings.length ? (
                record!.findings.map((f) => (
                  <p key={f.id}>
                    <Badge>{f.severity}</Badge> {words(f.category)} · {words(f.status)}{' '}
                    <Button
                      onClick={() => {
                        setNote('');
                        go('finding', f.id);
                      }}
                    >
                      View defect DEF-{f.id.slice(0, 8)}
                    </Button>
                  </p>
                ))
              ) : (
                <p>
                  No failed checks generated defects. Inconclusive observations are not counted as
                  passes.
                </p>
              )}
            </>
          )}
        </Drawer>
      )}
      {findingId && (
        <Drawer title="Defect details" onClose={() => close('finding')}>
          {finding.loading && !finding.data && <p role="status">Loading defect…</p>}
          {finding.error && <p role="alert">{finding.error}</p>}
          {finding.data && (
            <>
              <h3>
                DEF-{finding.data.id.slice(0, 8)} · {finding.data.title}
              </h3>
              <Badge>{finding.data.severity}</Badge>
              <p>
                {words(finding.data.category)} · <strong>{words(finding.data.status)}</strong>
              </p>
              <p>
                Suspected location: {words(finding.data.suspected_location)}. The original evidence
                confirms the failed comparison; the internal cause is not proven.
              </p>
              <div className="financial-details">
                <div>
                  <h4>Original expected result</h4>
                  <pre>{pretty(finding.data.expected)}</pre>
                </div>
                <div>
                  <h4>Original actual result</h4>
                  <pre>{pretty(finding.data.actual)}</pre>
                </div>
              </div>
              <Button onClick={() => go('investigation', finding.data!.first_investigation_id)}>
                Trace transaction and inspect SQL evidence
              </Button>
              {finding.data.source_run_id && (
                <Button onClick={() => go('run', finding.data!.source_run_id!)}>
                  Inspect original execution
                </Button>
              )}
              {finding.data.case_id && (
                <Link to={`/uat/cases?case=${finding.data.case_id}`}>Inspect linked test case</Link>
              )}
              <details>
                <summary>Linked requirements, affected records, and severity rule</summary>
                <pre>
                  {pretty({
                    requirements: finding.data.requirement_snapshot,
                    entities: finding.data.entities,
                    rule: finding.data.policy_snapshot,
                  })}
                </pre>
              </details>
              {finding.data.status !== 'RESOLVED' && (
                <form
                  className="financial-form"
                  onSubmit={(e) => {
                    e.preventDefault();
                    void act(finding.data!.status === 'OPEN' ? 'ready' : 'retest');
                  }}
                >
                  <label className="financial-field">
                    Correction or retest note
                    <textarea
                      aria-label="Correction or retest note"
                      required
                      maxLength={1000}
                      value={note}
                      onChange={(e) => setNote(e.target.value)}
                    />
                  </label>
                  <p>
                    Retests keep the original actions and inputs. Revised expectations are
                    explicitly recorded and verify the revised scenario, rather than proving a
                    system repair.
                  </p>
                  <Button type="submit" disabled={busy} tone="primary">
                    {finding.data.status === 'OPEN' ? 'Mark ready for retest' : 'Run linked retest'}
                  </Button>
                </form>
              )}
              {error && <p role="alert">{error}</p>}
              <h3>Retest history</h3>
              {finding.data.retests.length ? (
                finding.data.retests.map((test) => (
                  <div key={String(test.id)}>
                    <p>
                      {String(test.created_at)} ·{' '}
                      {String(test.execution_status ?? test.investigation_status ?? 'queued')} ·{' '}
                      {String(test.outcome ?? 'not yet verified')}
                      {test.expectations_changed === true ? ' · expectations changed' : ''}
                    </p>
                    {Boolean(test.run_id) && (
                      <Button onClick={() => go('run', String(test.run_id))}>
                        Inspect retest execution
                      </Button>
                    )}
                    {Boolean(test.observation_id) && (
                      <Button onClick={() => go('investigation', String(test.observation_id))}>
                        Inspect retest investigation
                      </Button>
                    )}
                  </div>
                ))
              ) : (
                <p>No retests recorded.</p>
              )}
              <h3>Status history</h3>
              {finding.data.history.map((entry) => (
                <p key={String(entry.id)}>
                  {String(entry.created_at)} · {words(String(entry.status))} · {String(entry.note)}
                </p>
              ))}
              <details>
                <summary>Failure occurrences (up to 100)</summary>
                {finding.data.occurrences.map((item) => (
                  <p key={`${item.investigation_id}:${item.check_key}`}>
                    {String(item.check_key)}{' '}
                    <Button onClick={() => go('investigation', String(item.investigation_id))}>
                      Inspect occurrence
                    </Button>
                  </p>
                ))}
              </details>
            </>
          )}
        </Drawer>
      )}
    </>
  );
}

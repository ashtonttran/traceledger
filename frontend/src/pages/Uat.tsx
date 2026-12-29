import { useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { api, useApi } from '../lib/api';
import { Badge, Button, Drawer, PageHeading, Panel } from '../components/ui';
import { AssuranceWorkflow } from '../components/AssuranceWorkflow';

type Json = Record<string, unknown>;
type Requirement = { id: string; title: string; description: string; acceptance_criteria: string };
type Case = {
  id: string;
  title: string;
  description: string;
  current_revision: number;
  requirement_ids: string[];
  definition: { steps: Step[] };
};
type Step = { title: string; kind: 'BROWSER' | 'SQL'; action: string; expected: unknown };
type StepResult = Step & {
  ordinal: number;
  status: string;
  actual: unknown;
  failure_message: string | null;
  duration_ms: string | null;
};
type Evidence = {
  id: string;
  ordinal: number;
  kind: 'SQL' | 'SCREENSHOT';
  payload: Json | null;
  sha256: string | null;
};
type Run = {
  id: string;
  case_id: string;
  revision: number;
  status: string;
  failure_message: string | null;
  elapsed_ms: number | string | null;
  context: Record<string, string>;
  steps: StepResult[];
  evidence: Evidence[];
  requirement_snapshot: Requirement[];
};
type Page<T> = { items: T[]; total: number; page: number; page_size: number };
function json(value: unknown) {
  return JSON.stringify(value, null, 2) ?? 'not observed';
}
function seconds(value: number | string | null) {
  return value === null ? 'not started' : `${(Number(value) / 1000).toFixed(2)} seconds`;
}
function Status({ value }: { value: string }) {
  return (
    <Badge
      tone={value === 'PASSED' ? 'green' : ['FAILED', 'ERROR'].includes(value) ? 'red' : 'neutral'}
    >
      {value}
    </Badge>
  );
}

function ExecutionDetail({ id, onClose }: { id: string; onClose: () => void }) {
  const [, setParams] = useSearchParams();
  const [investigating, setInvestigating] = useState(false);
  const [investigationError, setInvestigationError] = useState('');
  const result = useApi<Run>(`/uat/runs/${id}`, 1000);
  const run = result.data;
  const active = run?.steps.find((s) => s.status === 'RUNNING');
  const executed =
    run?.steps.filter((s) => ['PASSED', 'FAILED', 'ERROR'].includes(s.status)).length ?? 0;
  const blocked = run?.steps.filter((s) => s.status === 'BLOCKED').length ?? 0;
  return (
    <Drawer
      title="Execution details"
      onClose={onClose}
      subtitle="Browser actions and database observations are recorded separately. Blocked steps were not executed."
    >
      {result.loading && !run && <p role="status">Loading execution…</p>}
      {result.error && <p role="alert">{result.error}</p>}
      {run && (
        <>
          <div className="financial-actions">
            <Status value={run.status} />
            <strong>
              {run.case_id} · revision {run.revision}
            </strong>
            <span>{seconds(run.elapsed_ms)}</span>
            <span>
              {executed} executed of {run.steps.length} · {blocked} blocked
            </span>
            <Button onClick={result.refresh}>Refresh execution</Button>
            {['FAILED', 'ERROR', 'PASSED'].includes(run.status) && (
              <Button
                disabled={investigating}
                onClick={async () => {
                  setInvestigating(true);
                  setInvestigationError('');
                  try {
                    const found = await api<{ id: string }>(`/assurance/runs/${id}/investigate`, {
                      method: 'POST',
                      headers: { 'Content-Type': 'application/json' },
                      body: '{}',
                    });
                    setParams({ investigation: found.id });
                  } catch (error) {
                    setInvestigationError(
                      error instanceof Error ? error.message : 'Investigation could not start',
                    );
                  } finally {
                    setInvestigating(false);
                  }
                }}
              >
                Investigate and trace transaction
              </Button>
            )}
          </div>
          <p role="status">
            {active
              ? `Current step ${active.ordinal}: ${active.title}`
              : run.status === 'QUEUED'
                ? 'Waiting for the UAT worker'
                : run.status === 'RUNNING'
                  ? 'Preparing isolated fixtures or the next step'
                  : `Execution ${run.status.toLowerCase()}`}
          </p>
          {run.failure_message && <p className="financial-error">{run.failure_message}</p>}
          {investigationError && <p role="alert">{investigationError}</p>}
          <ol className="uat-steps">
            {run.steps.map((step) => (
              <li key={step.ordinal}>
                <details open={['RUNNING', 'FAILED', 'ERROR'].includes(step.status)}>
                  <summary>
                    <Status value={step.status} />{' '}
                    <strong>
                      {step.ordinal}. {step.title}
                    </strong>{' '}
                    · {step.kind === 'SQL' ? 'Database validation' : 'Browser interaction'} ·{' '}
                    {seconds(step.duration_ms)}
                  </summary>
                  <div className="financial-details">
                    <div>
                      <h3>Expected</h3>
                      <pre>{json(step.expected)}</pre>
                    </div>
                    <div>
                      <h3>Actual</h3>
                      <pre>{json(step.actual)}</pre>
                    </div>
                  </div>
                  {step.failure_message && (
                    <p className="financial-error">{step.failure_message}</p>
                  )}
                  {run.evidence
                    .filter((e) => e.ordinal === step.ordinal)
                    .map((e) => (
                      <div key={e.id}>
                        {e.kind === 'SQL' ? (
                          <details>
                            <summary>Inspect read-only SQL evidence</summary>
                            <p>
                              Template: {String(e.payload?.template_id)} · login:{' '}
                              {String(e.payload?.login ?? 'unavailable')}
                            </p>
                            <pre>{String(e.payload?.sql)}</pre>
                            <h4>Bound parameters</h4>
                            <pre>{json(e.payload?.parameters)}</pre>
                            <h4>Observed evidence</h4>
                            <pre>{json(e.payload)}</pre>
                          </details>
                        ) : (
                          <figure>
                            <img
                              className="uat-screenshot"
                              src={`/api/v1/uat/evidence/${e.id}`}
                              alt={`Failure screenshot for browser step ${step.ordinal}`}
                            />
                            <figcaption>
                              Saved browser evidence · sha-256 <code>{e.sha256}</code>
                            </figcaption>
                          </figure>
                        )}
                      </div>
                    ))}
                </details>
              </li>
            ))}
          </ol>
          <details>
            <summary>Related synthetic records</summary>
            <dl className="financial-details">
              {Object.entries(run.context).map(([key, value]) => (
                <div key={key}>
                  <dt>{key.replaceAll('_', ' ')}</dt>
                  <dd>
                    {['order_id', 'invoice_id', 'customer_id', 'receipt_id', 'credit_id'].includes(
                      key,
                    ) ? (
                      <Link
                        to={`/systems/target?resource=${({ order_id: 'orders', invoice_id: 'invoices', customer_id: 'customers', receipt_id: 'receipts', credit_id: 'credits' } as Record<string, string>)[key]}&record=${value}`}
                      >
                        {value}
                      </Link>
                    ) : (
                      value
                    )}
                  </dd>
                </div>
              ))}
            </dl>
          </details>
          <details>
            <summary>Requirement snapshot used for this execution</summary>
            <pre>{json(run.requirement_snapshot)}</pre>
          </details>
        </>
      )}
    </Drawer>
  );
}

export function Uat({ view }: { view: 'requirements' | 'cases' | 'executions' }) {
  const [params, setParams] = useSearchParams();
  const [q, setQ] = useState(params.get('q') ?? '');
  const [status, setStatus] = useState('');
  const [page, setPage] = useState(1);
  const [requirement, setRequirement] = useState<Requirement>({
    id: '',
    title: '',
    description: '',
    acceptance_criteria: '',
  });
  const [editing, setEditing] = useState(false);
  const [requirementOpen, setRequirementOpen] = useState(false);
  const [caseEditor, setCaseEditor] = useState(false);
  const [caseFields, setCaseFields] = useState({
    id: '',
    title: '',
    description: '',
    requirements: '',
    definition: '',
  });
  const [caseEditing, setCaseEditing] = useState(false);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const requestKey = useRef<{ caseId: string; key: string } | null>(null);
  const resource = view === 'executions' ? 'runs' : view;
  const listing = useApi<Page<Requirement & Case & Run>>(
    `/uat/${resource}?q=${encodeURIComponent(q)}&status=${status}&page=${page}`,
    3000,
  );
  const worker = useApi<{ worker: string }>('/uat/status', 5000);
  const selected = params.get('case');
  const detail = useApi<Case>(view === 'cases' && selected ? `/uat/cases/${selected}` : null);
  const allowed = useApi<Json>(view === 'cases' ? '/uat/catalog' : null);
  function select(key: string, value: string) {
    setParams((p) => {
      const n = new URLSearchParams(p);
      n.set(key, value);
      return n;
    });
  }
  function closeSelection(key: string) {
    setParams((previous) => {
      const next = new URLSearchParams(previous);
      next.delete(key);
      return next;
    });
  }
  async function saveRequirement(e: FormEvent) {
    e.preventDefault();
    setError('');
    setMessage('');
    setBusy(true);
    try {
      await api(`/uat/requirements${editing ? '/' + requirement.id : ''}`, {
        method: editing ? 'PUT' : 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(requirement),
      });
      setMessage(
        'Requirement saved. Existing executions retain their original requirement snapshot.',
      );
      setRequirementOpen(false);
      listing.refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to save requirement');
    } finally {
      setBusy(false);
    }
  }
  async function saveCase(e: FormEvent) {
    e.preventDefault();
    setError('');
    setMessage('');
    setBusy(true);
    try {
      const body = {
        id: caseFields.id,
        title: caseFields.title,
        description: caseFields.description,
        requirement_ids: caseFields.requirements
          .split(',')
          .map((v) => v.trim())
          .filter(Boolean),
        definition: JSON.parse(caseFields.definition),
      };
      await api(`/uat/cases${caseEditing ? '/' + body.id : ''}`, {
        method: caseEditing ? 'PUT' : 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      });
      setMessage('Test case saved as a new immutable revision.');
      select('case', body.id);
      setCaseEditor(false);
      detail.refresh();
      listing.refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to save test case');
    } finally {
      setBusy(false);
    }
  }
  async function execute(id: string) {
    setError('');
    setMessage('');
    setBusy(true);
    if (requestKey.current?.caseId !== id)
      requestKey.current = { caseId: id, key: crypto.randomUUID() };
    try {
      const run = await api<{ id: string }>('/uat/runs', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ case_id: id, idempotency_key: requestKey.current.key }),
      });
      requestKey.current = null;
      setParams({ run: run.id, case: id });
      setMessage('Execution queued with fresh, isolated synthetic fixtures.');
      listing.refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to queue execution');
    } finally {
      setBusy(false);
    }
  }
  const title = {
    requirements: 'Business requirements',
    cases: 'UAT test cases',
    executions: 'UAT execution history',
  }[view];
  return (
    <>
      <PageHeading
        eyebrow="Automated UAT · small synthetic fixtures"
        title={title}
        description="Existing migrated records are unchanged. Each execution gets fresh labeled records and its own accounting period; browser actions use the existing target ERP."
      />
      <div className="financial-actions">
        <Badge>UAT worker: {worker.data?.worker ?? 'checking'}</Badge>
        <Link to="/uat/requirements">Requirements</Link>
        <Link to="/uat/cases">Test cases</Link>
        <Link to="/uat/executions">Execution history</Link>
      </div>
      {worker.error && <p role="alert">{worker.error}</p>}
      {error && !requirementOpen && !caseEditor && !selected && (
        <p role="alert" className="financial-error">
          {error}
        </p>
      )}
      {message && !selected && <p role="status">{message}</p>}
      {view === 'requirements' && (
        <Button
          tone="primary"
          onClick={() => {
            setEditing(false);
            setError('');
            setRequirement({ id: '', title: '', description: '', acceptance_criteria: '' });
            setRequirementOpen(true);
          }}
        >
          New requirement
        </Button>
      )}
      {view === 'requirements' && requirementOpen && (
        <Drawer
          title={editing ? 'Edit requirement' : 'Create requirement'}
          onClose={() => setRequirementOpen(false)}
        >
          {error && <p role="alert">{error}</p>}
          <form className="financial-form" onSubmit={(e) => void saveRequirement(e)}>
            {(['id', 'title', 'description', 'acceptance_criteria'] as const).map((key) => (
              <label className="financial-field" key={key}>
                {key.replaceAll('_', ' ')}
                {['description', 'acceptance_criteria'].includes(key) ? (
                  <textarea
                    aria-label={`Requirement ${key.replaceAll('_', ' ')}`}
                    required
                    value={requirement[key]}
                    onChange={(e) => setRequirement({ ...requirement, [key]: e.target.value })}
                  />
                ) : (
                  <input
                    aria-label={`Requirement ${key}`}
                    required
                    disabled={editing && key === 'id'}
                    value={requirement[key]}
                    onChange={(e) => setRequirement({ ...requirement, [key]: e.target.value })}
                  />
                )}
              </label>
            ))}
            <Button disabled={busy} type="submit">
              Save requirement
            </Button>
            <Button type="button" onClick={() => setRequirementOpen(false)}>
              Cancel editing
            </Button>
          </form>
        </Drawer>
      )}
      <Panel title={title}>
        <div className="financial-form">
          <label className="financial-field">
            Search
            <input
              aria-label="Search UAT records"
              value={q}
              onChange={(e) => {
                setQ(e.target.value);
                setPage(1);
              }}
            />
          </label>
          {view === 'executions' && (
            <label className="financial-field">
              Execution status
              <select
                value={status}
                onChange={(e) => {
                  setStatus(e.target.value);
                  setPage(1);
                }}
              >
                <option value="">All</option>
                {['QUEUED', 'RUNNING', 'PASSED', 'FAILED', 'ERROR'].map((s) => (
                  <option key={s}>{s}</option>
                ))}
              </select>
            </label>
          )}
          <Button onClick={listing.refresh}>Refresh UAT records</Button>
        </div>
        {listing.loading && !listing.data && <p role="status">Loading UAT records…</p>}
        {listing.error && <p role="alert">{listing.error}</p>}
        {listing.data && (
          <>
            <div className="table-scroll">
              <table>
                <caption className="sr-only">Saved UAT records</caption>
                <thead>
                  <tr>
                    <th scope="col">Identifier</th>
                    <th scope="col">{view === 'executions' ? 'Test case' : 'Title'}</th>
                    <th scope="col">{view === 'executions' ? 'Status' : 'Details'}</th>
                    <th scope="col">Action</th>
                  </tr>
                </thead>
                <tbody>
                  {listing.data.items.map((item) => (
                    <tr key={item.id}>
                      <td className="financial-id">{item.id}</td>
                      <td>
                        {view === 'executions'
                          ? `${item.case_id} · revision ${item.revision}`
                          : item.title}
                      </td>
                      <td>
                        {view === 'executions' ? (
                          <Status value={item.status} />
                        ) : view === 'requirements' ? (
                          item.acceptance_criteria
                        ) : (
                          `revision ${item.current_revision}`
                        )}
                      </td>
                      <td>
                        <Button
                          onClick={() => {
                            if (view === 'requirements') {
                              setRequirement({
                                id: item.id,
                                title: item.title,
                                description: item.description,
                                acceptance_criteria: item.acceptance_criteria,
                              });
                              setEditing(true);
                              setError('');
                              setRequirementOpen(true);
                            } else select(view === 'cases' ? 'case' : 'run', item.id);
                          }}
                        >
                          {view === 'requirements' ? 'Edit' : 'Inspect'}
                        </Button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {!listing.data.items.length && (
                <p className="financial-empty">No matching UAT records.</p>
              )}
            </div>
            <div className="financial-pagination">
              <span>
                {listing.data.total} matching records · page {page}
              </span>
              <Button disabled={page === 1} onClick={() => setPage((p) => p - 1)}>
                Previous UAT page
              </Button>
              <Button
                disabled={page * 25 >= listing.data.total}
                onClick={() => setPage((p) => p + 1)}
              >
                Next UAT page
              </Button>
            </div>
          </>
        )}
      </Panel>
      {view === 'cases' && (
        <>
          {selected && !caseEditor && !params.get('run') && (
            <Drawer title="Test case details" onClose={() => closeSelection('case')}>
              {error && <p role="alert">{error}</p>}
              {message && <p role="status">{message}</p>}
              {detail.loading && !detail.data && <p role="status">Loading test case details…</p>}
              {detail.error && <p role="alert">{detail.error}</p>}
              {detail.data && (
                <Panel
                  title={detail.data.title}
                  subtitle={`Saved revision ${detail.data.current_revision}. SQL expectations are explicit values, independently defined from ERP posting logic.`}
                  action={
                    <Button
                      tone="primary"
                      disabled={busy}
                      onClick={() => void execute(detail.data!.id)}
                    >
                      Execute test case
                    </Button>
                  }
                >
                  <p>{detail.data.description}</p>
                  <p>
                    Linked requirements:{' '}
                    {detail.data.requirement_ids.map((id) => (
                      <Link key={id} to={`/uat/requirements?q=${id}`}>
                        {id}{' '}
                      </Link>
                    ))}
                  </p>
                  <ol className="uat-steps">
                    {detail.data.definition.steps.map((step, i) => (
                      <li key={i}>
                        <strong>
                          {i + 1}. {step.title}
                        </strong>{' '}
                        · {step.kind === 'SQL' ? 'Database validation' : 'Browser interaction'}
                        <details>
                          <summary>Expected result and predefined action</summary>
                          <pre>{json(step)}</pre>
                        </details>
                      </li>
                    ))}
                  </ol>
                  <div className="financial-actions">
                    {[true, false].map((edit) => (
                      <Button
                        key={String(edit)}
                        onClick={() => {
                          const c = detail.data!;
                          setCaseFields({
                            id: edit ? c.id : '',
                            title: c.title,
                            description: c.description,
                            requirements: c.requirement_ids.join(', '),
                            definition: json(c.definition),
                          });
                          setCaseEditing(edit);
                          setError('');
                          setCaseEditor(true);
                        }}
                      >
                        {edit ? 'Edit case as new revision' : 'Copy as new test case'}
                      </Button>
                    ))}
                  </div>
                </Panel>
              )}
            </Drawer>
          )}
          {caseEditor && (
            <Drawer
              title={caseEditing ? 'Save a new test revision' : 'Create a configured test case'}
              onClose={() => setCaseEditor(false)}
            >
              {error && <p role="alert">{error}</p>}
              <form className="financial-form" onSubmit={(e) => void saveCase(e)}>
                {(['id', 'title', 'description', 'requirements', 'definition'] as const).map(
                  (key) => (
                    <label className="financial-field" key={key}>
                      {key === 'definition'
                        ? 'Configuration JSON (predefined actions and SQL template ids only)'
                        : key === 'requirements'
                          ? 'Linked requirement ids, separated by commas'
                          : key}
                      {key === 'definition' ? (
                        <textarea
                          className="uat-definition"
                          aria-label="Test case configuration"
                          required
                          value={caseFields[key]}
                          onChange={(e) => setCaseFields({ ...caseFields, [key]: e.target.value })}
                        />
                      ) : (
                        <input
                          aria-label={`Test case ${key}`}
                          required
                          disabled={caseEditing && key === 'id'}
                          value={caseFields[key]}
                          onChange={(e) => setCaseFields({ ...caseFields, [key]: e.target.value })}
                        />
                      )}
                    </label>
                  ),
                )}
                <Button type="submit" disabled={busy}>
                  Save test case
                </Button>
                <Button type="button" onClick={() => setCaseEditor(false)}>
                  Cancel editing
                </Button>
              </form>
            </Drawer>
          )}
          <details>
            <summary>Available predefined browser actions and SQL assertion templates</summary>
            <p>
              SQL text is read-only evidence. It cannot be submitted or edited as an executable
              query.
            </p>
            <pre>{json(allowed.data)}</pre>
          </details>
        </>
      )}
      {params.get('run') && (
        <ExecutionDetail
          key={params.get('run')}
          id={params.get('run')!}
          onClose={() => closeSelection('run')}
        />
      )}
      <AssuranceWorkflow showPanel={view === 'executions'} />
    </>
  );
}

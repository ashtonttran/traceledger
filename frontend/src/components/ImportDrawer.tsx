import { useEffect, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { useNavigate } from 'react-router-dom';
import { useWorkspace } from '../context';
import { api, useApi } from '../lib/api';
import { count } from '../lib/format';
import type { ImportJob } from '../lib/types';
import { Badge, Button, Drawer, ErrorState, Icon, JobProgress, Loading } from './ui';
import { ColumnMapping } from './ColumnMapping';

export function ImportDrawer({
  initialJob,
  onClose,
}: {
  initialJob?: string;
  onClose: () => void;
}) {
  const workspace = useWorkspace();
  const navigate = useNavigate();
  const [file, setFile] = useState<File>();
  const [origin, setOrigin] = useState('');
  const [selection, setSelection] = useState('full');
  const [limit, setLimit] = useState('10000');
  const [error, setError] = useState('');
  const [sending, setSending] = useState(false);
  const [jobId, setJobId] = useState(initialJob);
  const [submitted, setSubmitted] = useState<ImportJob>();
  const jobQuery = useApi<ImportJob>(jobId ? `/imports/${jobId}` : null, 1000);
  const job = jobQuery.data ?? submitted;
  const notified = useRef('');
  useEffect(() => {
    if (job?.status === 'SUCCEEDED' && job.snapshot_id && notified.current !== job.id) {
      notified.current = job.id;
      workspace.selectDataset(job.snapshot_id);
      workspace.refresh();
    }
  }, [job, workspace]);
  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!file || !origin) {
      setError('Choose a workbook and declare its source.');
      return;
    }
    setError('');
    setSending(true);
    const params = new URLSearchParams({ filename: file.name, origin });
    if (selection === 'prefix') params.set('limit', limit);
    try {
      const result = await api<ImportJob>(`/imports?${params}`, {
        method: 'POST',
        body: file,
        headers: { 'Content-Type': 'application/octet-stream' },
      });
      setSubmitted(result);
      setJobId(result.id);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'The upload failed. Please retry.');
    } finally {
      setSending(false);
    }
  }
  return (
    <Drawer
      title={jobId ? 'Import details' : 'Import a dataset'}
      subtitle="Original files stay intact. Every selected row is accounted for."
      onClose={onClose}
    >
      {jobId ? (
        <>
          {jobQuery.error && <ErrorState message={jobQuery.error} retry={jobQuery.refresh} />}
          {!job && !jobQuery.error && <Loading label="Loading import progress" />}
          {job?.status === 'AWAITING_CONFIRMATION' && (
            <ColumnMapping
              key={jobId}
              id={jobId}
              confirmed={(saved) => {
                setSubmitted(saved);
                jobQuery.refresh();
              }}
            />
          )}
          {job && job.status !== 'AWAITING_CONFIRMATION' && (
            <>
              <div className="file-summary">
                <span className="file-icon">
                  <Icon name="file" size={25} />
                </span>
                <div>
                  <h3>{job.filename}</h3>
                  <p>
                    {job.origin === 'PUBLIC' ? 'Declared public source' : 'Synthetic practice data'}{' '}
                    · {count(job.uploaded_bytes)} bytes
                  </p>
                </div>
              </div>
              <JobProgress job={job} announceError />
              {job.status === 'SUCCEEDED' && (
                <div className="success-card">
                  <Icon name="shield" size={28} />
                  <h3>Snapshot saved and locked</h3>
                  <p>
                    {count(job.accepted_rows)} accepted · {count(job.quarantined_rows)} set aside
                    for review
                  </p>
                  {job.reused_snapshot && (
                    <p>
                      This file and selection were already imported. The saved snapshot was reused.
                    </p>
                  )}
                  <Button
                    tone="primary"
                    onClick={() => {
                      navigate(`/transactions?dataset=${job.snapshot_id}`);
                      onClose();
                    }}
                  >
                    Open dataset
                    <Icon name="arrow" />
                  </Button>
                </div>
              )}
              {job.status === 'FAILED' && (
                <Button
                  onClick={() => {
                    setJobId(undefined);
                    setSubmitted(undefined);
                  }}
                >
                  Upload a corrected file
                </Button>
              )}
              <div className="detail-note">
                <Icon name="lock" />
                <p>
                  Progress is stored in PostgreSQL. You can close this panel and return to the
                  import history. A failed import doesn’t save a partial dataset.
                </p>
              </div>
              <dl className="definition-list">
                <div>
                  <dt>Import reference</dt>
                  <dd className="mono">{job.id}</dd>
                </div>
                <div>
                  <dt>Selection</dt>
                  <dd>
                    {job.row_limit ? `First ${count(job.row_limit)} original rows` : 'Full dataset'}
                  </dd>
                </div>
              </dl>
            </>
          )}
        </>
      ) : (
        <form onSubmit={(event) => void submit(event)} className="import-form">
          <div className="step-label">
            <span>01</span> Choose a dataset
          </div>
          <label className="file-drop">
            <Icon name="upload" size={30} />
            <strong>{file?.name ?? 'Select a .csv or .xlsx file'}</strong>
            <span>
              {file
                ? `${count(file.size)} bytes · ready to upload`
                : 'The official public file or a labeled synthetic sample'}
            </span>
            <input
              type="file"
              aria-label="Dataset file"
              accept=".xlsx,.csv"
              disabled={sending}
              onChange={(event) => setFile(event.target.files?.[0])}
            />
          </label>
          <div className="step-label">
            <span>02</span> Tell us where it came from
          </div>
          <label className="field">
            Data source
            <select
              aria-label="Data source"
              required
              value={origin}
              disabled={sending}
              onChange={(event) => setOrigin(event.target.value)}
            >
              <option value="">Choose a source</option>
              <option value="PUBLIC">Public · user-declared public data</option>
              <option value="SYNTHETIC">Synthetic · clearly labeled practice data</option>
            </select>
          </label>
          <p className="field-help">
            This is your source declaration. Only public or clearly labeled synthetic data belongs
            in this workspace.
          </p>
          <div className="step-label">
            <span>03</span> Select the original rows
          </div>
          <label className="radio-card">
            <input
              type="radio"
              name="selection"
              checked={selection === 'full'}
              disabled={sending}
              onChange={() => setSelection('full')}
            />
            <span>
              <strong>Full dataset</strong>
              <small>All data rows, in sheet and row order.</small>
            </span>
            <Badge>Default</Badge>
          </label>
          <label className="radio-card">
            <input
              type="radio"
              name="selection"
              checked={selection === 'prefix'}
              disabled={sending}
              onChange={() => setSelection('prefix')}
            />
            <span>
              <strong>First number of rows</strong>
              <small>Select before validation, including problem rows.</small>
            </span>
          </label>
          {selection === 'prefix' && (
            <label className="field">
              Number of original rows
              <input
                required
                type="number"
                min="1"
                max="2000000"
                step="1"
                value={limit}
                disabled={sending}
                onChange={(event) => setLimit(event.target.value)}
              />
            </label>
          )}
          <div className="detail-note">
            <Icon name="shield" />
            <p>
              Amounts use exact decimal calculations. Unclear returns and invalid rows go to review,
              with their original values and a reason.
            </p>
          </div>
          {error && (
            <p className="form-error" role="alert">
              {error}
            </p>
          )}
          <Button
            type="submit"
            tone="primary"
            disabled={sending || !file || !origin}
            className="full-width"
          >
            <Icon name="upload" />
            {sending ? 'Preparing preview…' : 'Preview dataset'}
          </Button>
          {sending && (
            <p role="status" className="muted">
              Saving the file for preview. Ingestion starts only after confirmation.
            </p>
          )}
        </form>
      )}
    </Drawer>
  );
}

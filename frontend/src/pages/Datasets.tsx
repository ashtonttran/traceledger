import { useState } from 'react';
import { Link } from 'react-router-dom';
import { useWorkspace } from '../context';
import { useApi } from '../lib/api';
import { count, dateTime, shortId } from '../lib/format';
import type { Dataset, ImportJob, Page } from '../lib/types';
import {
  Button,
  Empty,
  ErrorState,
  Icon,
  JobProgress,
  Loading,
  OriginBadge,
  PageHeading,
  Pagination,
  Panel,
} from '../components/ui';

export function Datasets() {
  const workspace = useWorkspace();
  const [q, setQ] = useState('');
  const [page, setPage] = useState(1);
  const [size, setSize] = useState(25);
  const [jobPage, setJobPage] = useState(1);
  const datasets = useApi<Page<Dataset>>(
    `/datasets?${new URLSearchParams({ page: String(page), page_size: String(size), q })}`,
    5000,
  );
  const imports = useApi<Page<ImportJob>>(`/imports?page_size=5&page=${jobPage}`, 2000);
  return (
    <>
      <PageHeading
        eyebrow="data management"
        title="Dataset library"
        description="Bring in a workbook. Keep its original rows, its history, and every review reason."
        action={
          <Button tone="primary" onClick={() => workspace.openImport()}>
            <Icon name="upload" />
            Import dataset
          </Button>
        }
      />
      <Panel
        title="Saved snapshots"
        subtitle="Each snapshot represents one original file and one row selection."
        action={
          <span className="subtle-count">
            {datasets.data ? `${count(datasets.data.total)} snapshots` : 'Loading'}
          </span>
        }
      >
        <div className="table-toolbar">
          <label className="search-input">
            <Icon name="search" />
            <input
              aria-label="Search datasets"
              value={q}
              placeholder="Search filename, source, or snapshot ID…"
              onChange={(event) => {
                setQ(event.target.value);
                setPage(1);
              }}
            />
          </label>
          <Button
            aria-label="Refresh datasets"
            onClick={() => {
              datasets.refresh();
              workspace.refresh();
            }}
          >
            <Icon name="refresh" />
            Refresh
          </Button>
        </div>
        {datasets.error && <ErrorState message={datasets.error} retry={datasets.refresh} />}
        {datasets.loading && !datasets.data ? (
          <Loading />
        ) : datasets.data?.items.length ? (
          <>
            <div className="table-scroll">
              <table>
                <thead>
                  <tr>
                    <th>Dataset</th>
                    <th>Source</th>
                    <th className="numeric">Source rows</th>
                    <th className="numeric">Accepted</th>
                    <th className="numeric">Review</th>
                    <th>Saved</th>
                    <th>
                      <span className="sr-only">Open</span>
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {datasets.data.items.map((dataset) => (
                    <tr key={dataset.id}>
                      <td>
                        <div className="cell-with-icon">
                          <Icon name="file" />
                          <div>
                            <strong>{dataset.input_filename}</strong>
                            <small className="mono">{shortId(dataset.id)}</small>
                          </div>
                        </div>
                      </td>
                      <td>
                        <OriginBadge origin={dataset.origin} />
                      </td>
                      <td className="numeric">{count(dataset.source_count)}</td>
                      <td className="numeric accepted-text">{count(dataset.accepted_count)}</td>
                      <td className="numeric review-text">{count(dataset.quarantined_count)}</td>
                      <td className="muted nowrap">{dateTime(dataset.created_at)}</td>
                      <td>
                        <Link
                          className="icon-link"
                          aria-label={`Open ${dataset.input_filename}`}
                          to={`/transactions?dataset=${dataset.id}`}
                        >
                          <Icon name="arrow" />
                        </Link>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <Pagination
              page={page}
              size={size}
              total={datasets.data.total}
              onPage={setPage}
              onSize={(value) => {
                setSize(value);
                setPage(1);
              }}
            />
          </>
        ) : (
          !datasets.error && (
            <Empty title={q ? 'No matching snapshots' : 'No datasets imported yet'}>
              Try another search, or import your first CSV or XLSX dataset.
            </Empty>
          )
        )}
      </Panel>
      <Panel
        title="Import activity"
        subtitle="Uploads waiting for confirmation, queued, running, completed, and failed imports are saved in the database."
        className="spaced-panel"
      >
        {imports.error ? (
          <ErrorState message={imports.error} retry={imports.refresh} />
        ) : imports.loading && !imports.data ? (
          <Loading />
        ) : imports.data?.items.length ? (
          <>
            <div className="import-history">
              {imports.data.items.map((job) => (
                <article key={job.id}>
                  <div className="history-heading">
                    <span className="file-icon">
                      <Icon name="file" />
                    </span>
                    <div>
                      <strong>{job.filename}</strong>
                      <small>
                        {dateTime(job.created_at)} ·{' '}
                        {job.row_limit ? `First ${count(job.row_limit)} rows` : 'Full dataset'}
                      </small>
                    </div>
                    <Button onClick={() => workspace.openImport(job.id)}>
                      View import
                      <Icon name="arrow" size={14} />
                    </Button>
                  </div>
                  <JobProgress job={job} />
                </article>
              ))}
            </div>
            <Pagination page={jobPage} size={5} total={imports.data.total} onPage={setJobPage} />
          </>
        ) : (
          <Empty title="No dashboard import jobs yet">
            Existing snapshots are still available above. New dashboard uploads will appear here.
          </Empty>
        )}
      </Panel>
    </>
  );
}

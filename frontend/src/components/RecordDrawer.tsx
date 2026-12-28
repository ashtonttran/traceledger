import { useApi } from '../lib/api';
import { money, reasonLabel } from '../lib/format';
import type { SourceRow } from '../lib/types';
import { Badge, Drawer, ErrorState, Icon, Loading } from './ui';

export function RecordDrawer({
  snapshotId,
  rowId,
  onClose,
}: {
  snapshotId: string;
  rowId: string;
  onClose: () => void;
}) {
  const query = useApi<SourceRow>(`/datasets/${snapshotId}/rows/${rowId}`);
  const row = query.data;
  return (
    <Drawer
      title="Source record"
      subtitle="The original values and their exact location in the workbook."
      onClose={onClose}
    >
      {query.loading && !row && <Loading label="Loading the source row" />}
      {query.error && <ErrorState message={query.error} retry={query.refresh} />}
      {row && (
        <>
          <div className="record-status">
            <Badge tone={row.disposition === 'ACCEPTED' ? 'green' : 'amber'}>
              {row.disposition === 'ACCEPTED' ? 'Accepted' : 'Needs review'}
            </Badge>
            <span>
              {row.sheet_name} · row {row.row_ordinal}
            </span>
          </div>
          {row.reasons.length > 0 && (
            <div className="review-callout">
              <Icon name="alert" />
              <div>
                <h3>Why this row was set aside</h3>
                <ul>
                  {row.reasons.map((reason) => (
                    <li key={reason}>
                      {reasonLabel[reason] ?? reason}
                      <small className="mono">{reason}</small>
                    </li>
                  ))}
                </ul>
              </div>
            </div>
          )}
          <h3 className="section-title">Original workbook values</h3>
          <dl className="raw-values">
            {Object.entries(row.raw_values).map(([name, cell]) => (
              <div key={name}>
                <dt>
                  {name}
                  <span>{cell.type}</span>
                </dt>
                <dd>
                  {cell.value == null ? (
                    <span className="muted">Not supplied</span>
                  ) : (
                    String(cell.value)
                  )}
                </dd>
              </div>
            ))}
          </dl>
          <h3 className="section-title">Checked values</h3>
          <dl className="definition-list">
            <div>
              <dt>Accepted amount</dt>
              <dd>
                {row.amount_gbp == null
                  ? 'Not normalized · row needs review'
                  : money(row.amount_gbp)}
              </dd>
            </div>
            <div>
              <dt>Customer status</dt>
              <dd>{row.customer_status ?? 'Not normalized'}</dd>
            </div>
          </dl>
          <h3 className="section-title">Source fingerprints</h3>
          <dl className="definition-list">
            <div>
              <dt>Stable source row ID</dt>
              <dd className="mono hash">{row.id}</dd>
            </div>
            <div>
              <dt>Original values · SHA-256</dt>
              <dd className="mono hash">{row.payload_sha256}</dd>
            </div>
          </dl>
          <div className="detail-note">
            <Icon name="link" />
            <p>
              Repeated lines have different source row IDs because each physical workbook row is
              preserved.
            </p>
          </div>
        </>
      )}
    </Drawer>
  );
}

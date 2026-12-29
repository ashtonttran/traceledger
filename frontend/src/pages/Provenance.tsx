import { useState } from 'react';
import { useWorkspace } from '../context';
import { count, dateTime } from '../lib/format';
import { Badge, Button, Icon, OriginBadge, PageHeading, Panel } from '../components/ui';
import { DatasetGate } from './Overview';

export function Provenance() {
  const { selected: dataset } = useWorkspace();
  const [downloading, setDownloading] = useState(false);
  const [downloadError, setDownloadError] = useState('');
  async function downloadManifest() {
    if (!dataset) return;
    setDownloading(true);
    setDownloadError('');
    try {
      const result = await fetch(`/api/v1/datasets/${dataset.id}/manifest`);
      if (!result.ok) throw new Error('The manifest could not be downloaded. Please try again.');
      const url = URL.createObjectURL(await result.blob());
      const link = document.createElement('a');
      link.href = url;
      link.download = `traceledger-${dataset.id.slice(0, 8)}-manifest.json`;
      document.body.append(link);
      link.click();
      link.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 10000);
    } catch (error) {
      setDownloadError(error instanceof Error ? error.message : 'Download failed.');
    } finally {
      setDownloading(false);
    }
  }
  return (
    <>
      <PageHeading
        eyebrow="source & lineage"
        title="Know exactly where it came from."
        description="The original file, its attribution, the rules applied, and a verifiable snapshot summary."
        action={
          dataset && (
            <Button onClick={() => void downloadManifest()} disabled={downloading}>
              <Icon name="download" />
              Download manifest
            </Button>
          )
        }
      />
      {downloadError && (
        <p className="form-error" role="alert">
          {downloadError}
        </p>
      )}
      <DatasetGate>
        {dataset && (
          <>
            <div className="provenance-grid">
              <Panel
                title="Dataset identity"
                subtitle="A permanent reference to this selected population."
                action={<OriginBadge origin={dataset.origin} />}
              >
                <dl className="definition-list padded">
                  <div>
                    <dt>Original filename</dt>
                    <dd>{dataset.input_filename}</dd>
                  </div>
                  <div>
                    <dt>Snapshot ID</dt>
                    <dd className="mono hash">{dataset.id}</dd>
                  </div>
                  <div>
                    <dt>Saved</dt>
                    <dd>{dateTime(dataset.created_at)}</dd>
                  </div>
                  <div>
                    <dt>Source selection</dt>
                    <dd>
                      {dataset.manifest.selection.limit
                        ? `First ${count(dataset.manifest.selection.limit)} raw rows`
                        : 'Full workbook'}
                    </dd>
                  </div>
                  <div>
                    <dt>Selection order</dt>
                    <dd>Workbook sheet order, then original row order. Headers excluded.</dd>
                  </div>
                  <div>
                    <dt>Source rules</dt>
                    <dd className="mono">{dataset.rules_version}</dd>
                  </div>
                  {dataset.manifest.synthetic_fixture && (
                    <div>
                      <dt>Sample generator</dt>
                      <dd>
                        {dataset.manifest.synthetic_fixture.version} · seed{' '}
                        {dataset.manifest.synthetic_fixture.seed}
                      </dd>
                    </div>
                  )}
                </dl>
              </Panel>
              <Panel
                title="Attribution & use"
                subtitle="Public and simulated data stay clearly distinguishable."
              >
                <div className="attribution">
                  <span className="source-symbol">
                    <Icon name="link" size={30} />
                  </span>
                  <h3>
                    {dataset.origin === 'PUBLIC'
                      ? 'Declared public dataset'
                      : 'Independent synthetic sample'}
                  </h3>
                  <p>{dataset.citation}</p>
                  <div className="license-box">
                    <span>Source license</span>
                    <strong>{dataset.license}</strong>
                  </div>
                  <p className="field-help">
                    The source label is declared at import. A matching fingerprint confirms
                    unchanged content, not the authenticity of a source declaration.
                  </p>
                </div>
              </Panel>
            </div>
            <Panel
              title="Content fingerprints"
              subtitle="SHA-256 values for the original file and the canonical snapshot manifest."
              action={
                <Badge tone={dataset.manifest_verified ? 'green' : 'red'}>
                  {dataset.manifest_verified ? 'Manifest matches' : 'Manifest mismatch'}
                </Badge>
              }
              className="spaced-panel"
            >
              <div className="fingerprints">
                <div>
                  <span className="hash-icon">
                    <Icon name="file" />
                  </span>
                  <div>
                    <h3>Original source file</h3>
                    <code>{dataset.file_sha256}</code>
                    <p>The exact file is retained in the raw archive.</p>
                  </div>
                </div>
                <div>
                  <span className="hash-icon">
                    <Icon name="shield" />
                  </span>
                  <div>
                    <h3>Snapshot manifest</h3>
                    <code>{dataset.manifest_sha256}</code>
                    <p>Verified against canonical, sorted JSON stored with this snapshot.</p>
                  </div>
                </div>
              </div>
            </Panel>
            <div className="provenance-bottom">
              <Panel
                title="Selected source groups"
                subtitle="XLSX sheet rows or CSV logical record numbers remain attached to every row, including quoted multiline CSV records."
              >
                <div className="table-scroll">
                  <table>
                    <thead>
                      <tr>
                        <th>Sheet</th>
                        <th>Order</th>
                        <th className="numeric">Selected raw rows</th>
                      </tr>
                    </thead>
                    <tbody>
                      {dataset.manifest.sheets.map((sheet) => (
                        <tr key={sheet.name}>
                          <td>
                            <Icon name="rows" /> <strong>{sheet.name}</strong>
                          </td>
                          <td>{sheet.ordinal}</td>
                          <td className="numeric">{count(sheet.selected_rows)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </Panel>
              <Panel
                title="Transformation notice"
                subtitle="What changed during source validation."
              >
                <p className="notice-text">{dataset.manifest.transformation_notice}</p>
                <div className="panel-footnote">
                  Fingerprints detect changes when compared with trusted values. They do not prevent
                  a privileged owner from changing both data and stored hashes.
                </div>
              </Panel>
            </div>
            {dataset.manifest.column_mapping && (
              <Panel
                title="Saved column mapping"
                subtitle={`Mapping version ${dataset.manifest.column_mapping_version}. Unmapped source columns remain in the original records.`}
              >
                {Object.entries(dataset.manifest.column_mapping).map(([sheet, mapping]) => (
                  <div className="table-scroll" key={sheet}>
                    <table>
                      <caption>Confirmed mappings · {sheet}</caption>
                      <thead>
                        <tr>
                          <th scope="col">Transaction field</th>
                          <th scope="col">Original column</th>
                        </tr>
                      </thead>
                      <tbody>
                        {Object.entries(mapping).map(([field, source]) => (
                          <tr key={field}>
                            <td>{field}</td>
                            <td>{source ?? 'Not mapped'}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                ))}
              </Panel>
            )}
          </>
        )}
      </DatasetGate>
    </>
  );
}

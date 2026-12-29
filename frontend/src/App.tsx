import { Component, useCallback, useMemo, useState } from 'react';
import type { ReactNode } from 'react';
import { NavLink, Navigate, Route, Routes, useLocation, useSearchParams } from 'react-router-dom';
import { WorkspaceContext } from './context';
import { useApi } from './lib/api';
import { count } from './lib/format';
import type { Dataset, DatasetDetail, Page, SystemHealth } from './lib/types';
import { ImportDrawer } from './components/ImportDrawer';
import { Badge, Button, Icon } from './components/ui';
import { Overview } from './pages/Overview';
import { Datasets } from './pages/Datasets';
import { Transactions } from './pages/Transactions';
import { Validation } from './pages/Validation';
import { Provenance } from './pages/Provenance';
import { Financial, Lineage } from './pages/Financial';
import { Uat } from './pages/Uat';

const navigation = [
  { path: '/overview', label: 'Overview', icon: 'grid' },
  { path: '/datasets', label: 'Datasets & imports', icon: 'layers' },
  { path: '/transactions', label: 'Transactions', icon: 'rows' },
  { path: '/validation', label: 'Validation', icon: 'shield' },
  { path: '/quarantine', label: 'Review queue', icon: 'alert' },
  { path: '/provenance', label: 'Provenance', icon: 'link' },
  { path: '/systems/legacy', label: 'Legacy ERP', icon: 'layers' },
  { path: '/systems/target', label: 'Target ERP', icon: 'rows' },
  { path: '/systems/subledger', label: 'Accounts receivable', icon: 'database' },
  { path: '/systems/general-ledger', label: 'General ledger', icon: 'file' },
  { path: '/systems/migration', label: 'Migration', icon: 'arrow' },
  { path: '/systems/integration', label: 'Integration', icon: 'pulse' },
  { path: '/systems/lineage', label: 'Transaction lineage', icon: 'link' },
  { path: '/uat/requirements', label: 'UAT requirements', icon: 'file' },
  { path: '/uat/cases', label: 'UAT test cases', icon: 'shield' },
  { path: '/uat/executions', label: 'UAT execution history', icon: 'clock' },
];

export class AppBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() {
    return { failed: true };
  }
  render() {
    return this.state.failed ? (
      <div className="fatal-error">
        <h1>This view couldn’t be displayed.</h1>
        <p>Your imported records are still saved. Reload the workspace to try again.</p>
        <Button onClick={() => window.location.reload()}>Reload workspace</Button>
      </div>
    ) : (
      this.props.children
    );
  }
}

export default function App() {
  const location = useLocation();
  const [params, setParams] = useSearchParams();
  const datasets = useApi<Page<Dataset>>('/datasets?page_size=100');
  const selectedId = params.get('dataset') || datasets.data?.items[0]?.id || null;
  const detail = useApi<DatasetDetail>(selectedId ? `/datasets/${selectedId}` : null);
  const system = useApi<SystemHealth>('/system', 10000);
  const [importPanel, setImportPanel] = useState<{ jobId?: string } | null>(null);
  const [mobileNav, setMobileNav] = useState(false);
  const selectDataset = useCallback(
    (id: string) => {
      setParams((previous) => {
        const next = new URLSearchParams(previous);
        next.set('dataset', id);
        next.delete('reason');
        next.delete('row');
        return next;
      });
    },
    [setParams],
  );
  const refresh = useCallback(() => {
    datasets.refresh();
    detail.refresh();
  }, [datasets.refresh, detail.refresh]);
  const openImport = useCallback((jobId?: string) => setImportPanel({ jobId }), []);
  const workspace = useMemo(
    () => ({
      datasets: datasets.data?.items ?? [],
      selectedId,
      selected: detail.data,
      loading: datasets.loading || detail.loading,
      error: datasets.error ?? detail.error,
      refresh,
      selectDataset,
      openImport,
      system: system.data,
      systemError: system.error,
      refreshSystem: system.refresh,
    }),
    [
      datasets.data,
      datasets.loading,
      datasets.error,
      detail.data,
      detail.loading,
      detail.error,
      selectedId,
      refresh,
      selectDataset,
      openImport,
      system.data,
      system.error,
      system.refresh,
    ],
  );
  const title = navigation.find((item) => item.path === location.pathname)?.label ?? 'Workspace';
  const connected =
    system.data?.api === 'online' &&
    system.data.database === 'online' &&
    system.data.worker === 'online' &&
    system.data.financial_worker === 'online' &&
    system.data.schema_revision === system.data.expected_schema_revision &&
    !system.error;
  const search = selectedId ? `?dataset=${selectedId}` : '';
  const available = datasets.data?.items ?? [];
  return (
    <WorkspaceContext.Provider value={workspace}>
      <a href="#main-content" className="skip-link">
        Skip to main content
      </a>
      {mobileNav && (
        <button
          aria-label="Close navigation"
          className="nav-scrim"
          onClick={() => setMobileNav(false)}
        />
      )}
      <aside className={`sidebar ${mobileNav ? 'is-open' : ''}`}>
        <NavLink to={`/overview${search}`} className="brand" onClick={() => setMobileNav(false)}>
          <span className="brand-mark">
            <svg viewBox="0 0 32 32" aria-hidden="true">
              <path d="M7 7h18M16 7v20M7 17h10m-1 10h9" />
            </svg>
          </span>
          <div>
            <strong>traceledger</strong>
            <small>financial assurance workspace</small>
          </div>
        </NavLink>
        <div className="workspace-label">
          <span className="workspace-square">tl</span>
          <div>
            <strong>Local workspace</strong>
            <small>Independent portfolio project</small>
          </div>
          <Icon name="lock" size={14} />
        </div>
        <div className="nav-section-title">WORKSPACE</div>
        <nav aria-label="Main navigation">
          {navigation.map((item) => (
            <NavLink
              to={`${item.path}${search}`}
              className={({ isActive }) => `nav-link ${isActive ? 'active' : ''}`}
              key={item.path}
              onClick={() => setMobileNav(false)}
            >
              <Icon name={item.icon} />
              <span>{item.label}</span>
              {item.path === '/quarantine' && detail.data && detail.data.quarantined_count > 0 && (
                <span className="nav-count">{count(detail.data.quarantined_count)}</span>
              )}
            </NavLink>
          ))}
        </nav>
        <div className="sidebar-bottom">
          <div className="source-scope">
            <Icon name="shield" size={22} />
            <strong>Built around the evidence.</strong>
            <p>Original source rows. Clear review reasons. A traceable starting point.</p>
            <span>Public & synthetic data only</span>
          </div>
          <div className="sidebar-version">
            <span className="tiny-dot" />
            Local environment<code>v0.2.0</code>
          </div>
        </div>
      </aside>
      <div className="app-frame">
        <header className="topbar">
          <div className="breadcrumb">
            <Button
              className="mobile-menu"
              tone="quiet"
              aria-label="Open navigation"
              aria-expanded={mobileNav}
              onClick={() => setMobileNav(!mobileNav)}
            >
              <Icon name="menu" />
            </Button>
            <span>Workspace</span>
            <Icon name="chevron" size={12} />
            <strong>{title}</strong>
          </div>
          <div className="topbar-actions">
            <span className={`connection-chip ${connected ? '' : 'attention'}`}>
              <i />
              {connected
                ? 'All systems connected'
                : system.error
                  ? 'Connection unavailable'
                  : system.data
                    ? 'Connection needs attention'
                    : 'Checking connections'}
            </span>
            <Badge>Local only</Badge>
          </div>
        </header>
        <div className="dataset-context">
          <span>
            <Icon name="database" size={15} />
            Active dataset
          </span>
          <select
            aria-label="Active dataset"
            value={selectedId ?? ''}
            onChange={(event) => selectDataset(event.target.value)}
            disabled={!available.length}
          >
            <option value="" disabled>
              {datasets.error
                ? 'Unable to load datasets'
                : available.length
                  ? 'Choose a dataset'
                  : 'No dataset selected'}
            </option>
            {selectedId && !available.some((item) => item.id === selectedId) && (
              <option value={selectedId}>{detail.data?.input_filename ?? selectedId}</option>
            )}
            {available.map((item) => (
              <option key={item.id} value={item.id}>
                {item.input_filename} · {count(item.source_count)} rows · {item.id.slice(0, 6)}
              </option>
            ))}
          </select>
          {detail.data && (
            <span className="context-rule">
              Rules <code>{detail.data.rules_version}</code>
            </span>
          )}
        </div>
        <main id="main-content" tabIndex={-1}>
          <Routes>
            <Route path="/" element={<Navigate to={`/overview${search}`} replace />} />
            <Route path="/overview" element={<Overview />} />
            <Route path="/datasets" element={<Datasets />} />
            <Route path="/transactions" element={<Transactions key="transactions" />} />
            <Route path="/validation" element={<Validation />} />
            <Route path="/quarantine" element={<Transactions review key="review" />} />
            <Route path="/provenance" element={<Provenance />} />
            <Route path="/systems/legacy" element={<Financial key="legacy" kind="legacy" />} />
            <Route path="/systems/target" element={<Financial key="target" kind="target" />} />
            <Route
              path="/systems/subledger"
              element={<Financial key="subledger" kind="subledger" />}
            />
            <Route
              path="/systems/general-ledger"
              element={<Financial key="gl" kind="general-ledger" />}
            />
            <Route
              path="/systems/migration"
              element={<Financial key="migration" kind="migration" />}
            />
            <Route
              path="/systems/integration"
              element={<Financial key="integration" kind="integration" />}
            />
            <Route path="/systems/lineage" element={<Lineage />} />
            <Route
              path="/uat/requirements"
              element={<Uat key="uat-requirements" view="requirements" />}
            />
            <Route path="/uat/cases" element={<Uat key="uat-cases" view="cases" />} />
            <Route path="/uat/executions" element={<Uat key="uat-runs" view="executions" />} />
            <Route
              path="*"
              element={
                <div className="empty-state">
                  <h1>Page not found</h1>
                  <p>Choose a workspace view from the navigation.</p>
                </div>
              }
            />
          </Routes>
        </main>
        <footer className="app-footer">
          <span>
            traceledger <span className="footer-divider">/</span> a traceable foundation for better
            checks
          </span>
          <span>Local workspace · public & simulated data</span>
        </footer>
      </div>
      {importPanel && (
        <ImportDrawer initialJob={importPanel.jobId} onClose={() => setImportPanel(null)} />
      )}
    </WorkspaceContext.Provider>
  );
}

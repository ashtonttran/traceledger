import { createContext, useContext } from 'react';
import type { Dataset, DatasetDetail, SystemHealth } from './lib/types';

export interface Workspace {
  datasets: Dataset[];
  selectedId: string | null;
  selected?: DatasetDetail;
  loading: boolean;
  error?: string;
  refresh: () => void;
  selectDataset: (id: string) => void;
  openImport: (jobId?: string) => void;
  system?: SystemHealth;
  systemError?: string;
  refreshSystem: () => void;
}
export const WorkspaceContext = createContext<Workspace | null>(null);
export function useWorkspace() {
  const context = useContext(WorkspaceContext);
  if (!context) throw new Error('Workspace context is required');
  return context;
}

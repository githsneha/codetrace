import { useCallback, useEffect, useState } from 'react';
import { Sidebar, type PageKey } from './components/Sidebar';
import { AssistantPage } from './pages/AssistantPage';
import { BugInvestigationPage } from './pages/BugInvestigationPage';
import { DashboardPage } from './pages/DashboardPage';
import { DependencyExplorerPage } from './pages/DependencyExplorerPage';
import { EvaluationPage } from './pages/EvaluationPage';
import { ImpactAnalysisPage } from './pages/ImpactAnalysisPage';
import { RepositoriesPage } from './pages/RepositoriesPage';
import { SettingsPage } from './pages/SettingsPage';
import { api } from './services/api';
import type { DashboardStats, HealthStatus, Repository } from './types';

export function App() {
  const [page, setPage] = useState<PageKey>('dashboard');
  const [repos, setRepos] = useState<Repository[]>([]);
  const [stats, setStats] = useState<DashboardStats | null>(null);
  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [selectedRepoId, setSelectedRepoId] = useState('');
  const [impactSymbol, setImpactSymbol] = useState<string | undefined>(undefined);
  const [loading, setLoading] = useState(true);
  const [backendError, setBackendError] = useState('');

  const refreshAll = useCallback(async () => {
    try {
      const [r, d, h] = await Promise.all([api.listRepos(), api.dashboard(), api.health()]);
      setRepos(r);
      setStats(d);
      setHealth(h);
      setBackendError('');
      setSelectedRepoId((prev) => {
        if (prev && r.some((x) => x.id === prev)) return prev;
        const firstIndexed = r.find((x) => x.status === 'completed');
        return firstIndexed?.id || r[0]?.id || '';
      });
    } catch (err: any) {
      setBackendError(err.message || 'Could not reach CodeTrace backend API at http://127.0.0.1:8000');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    refreshAll();
  }, [refreshAll]);

  const handleJumpToImpact = (symbolName: string) => {
    setImpactSymbol(symbolName);
    setPage('impact');
  };

  return (
    <div className="h-screen w-screen flex bg-[#0b0d11] text-[#e6e9ef] overflow-hidden">
      <Sidebar
        active={page}
        onNavigate={setPage}
        graphBackend={health?.graph_backend}
        llmConfigured={health?.llm_configured}
      />

      <main className="flex-1 min-w-0 overflow-y-auto flex flex-col">
        {backendError && (
          <div className="px-6 py-2.5 bg-rose-500/10 border-b border-rose-500/30 text-[12.5px] text-rose-200 flex items-center justify-between">
            <span>{backendError}</span>
            <button onClick={refreshAll} className="underline text-xs cursor-pointer">
              Retry
            </button>
          </div>
        )}

        <div className="flex-1">
          {page === 'dashboard' && (
            <DashboardPage stats={stats} loading={loading} onNavigate={setPage} />
          )}
          {page === 'repositories' && (
            <RepositoriesPage
              repos={repos}
              onRefresh={refreshAll}
              selectedRepoId={selectedRepoId}
              onSelectRepo={setSelectedRepoId}
            />
          )}
          {page === 'assistant' && (
            <AssistantPage
              repos={repos}
              selectedRepoId={selectedRepoId}
              onSelectRepo={setSelectedRepoId}
            />
          )}
          {page === 'bug-investigation' && (
            <BugInvestigationPage
              repos={repos}
              selectedRepoId={selectedRepoId}
              onSelectRepo={setSelectedRepoId}
            />
          )}
          {page === 'dependencies' && (
            <DependencyExplorerPage
              repos={repos}
              selectedRepoId={selectedRepoId}
              onSelectRepo={setSelectedRepoId}
              onJumpToImpact={handleJumpToImpact}
            />
          )}
          {page === 'impact' && (
            <ImpactAnalysisPage
              repos={repos}
              selectedRepoId={selectedRepoId}
              onSelectRepo={setSelectedRepoId}
              initialSymbol={impactSymbol}
            />
          )}
          {page === 'evaluation' && (
            <EvaluationPage
              repos={repos}
              selectedRepoId={selectedRepoId}
              onSelectRepo={setSelectedRepoId}
            />
          )}
          {page === 'settings' && <SettingsPage onUpdated={refreshAll} />}
        </div>
      </main>
    </div>
  );
}

export default App;

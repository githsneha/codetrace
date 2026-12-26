import { useEffect, useState } from 'react';
import { Activity, Loader2, Search } from 'lucide-react';
import { RepoSelector } from '../components/Common';
import { GraphCanvas } from '../components/GraphCanvas';
import { api } from '../services/api';
import type { ImpactResponse, Repository, SymbolEntry } from '../types';

export function ImpactAnalysisPage({
  repos,
  selectedRepoId,
  onSelectRepo,
  initialSymbol,
}: {
  repos: Repository[];
  selectedRepoId: string;
  onSelectRepo: (id: string) => void;
  initialSymbol?: string;
}) {
  const indexed = repos.filter((r) => r.status === 'completed');
  const activeRepoId = indexed.some((r) => r.id === selectedRepoId)
    ? selectedRepoId
    : indexed[0]?.id || '';

  const [symbolQuery, setSymbolQuery] = useState(initialSymbol || '');
  const [symbols, setSymbols] = useState<SymbolEntry[]>([]);
  const [maxDepth, setMaxDepth] = useState(4);
  const [loading, setLoading] = useState(false);
  const [impact, setImpact] = useState<ImpactResponse | null>(null);
  const [err, setErr] = useState('');

  useEffect(() => {
    if (initialSymbol) {
      setSymbolQuery(initialSymbol);
    }
  }, [initialSymbol]);

  useEffect(() => {
    if (!activeRepoId) {
      setSymbols([]);
      return;
    }
    api.listSymbols(activeRepoId, symbolQuery || undefined).then(setSymbols).catch(() => {});
  }, [activeRepoId, symbolQuery]);

  const runAnalysis = async (nameOverride?: string) => {
    const sym = (nameOverride ?? symbolQuery).trim();
    if (!activeRepoId || !sym) return;
    setLoading(true);
    setErr('');
    try {
      const res = await api.analyzeImpact(activeRepoId, { symbol_name: sym, max_depth: maxDepth });
      setImpact(res);
    } catch (e: any) {
      setErr(e.message || 'Impact analysis failed');
      setImpact(null);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (activeRepoId && initialSymbol) {
      runAnalysis(initialSymbol);
    }
  }, [activeRepoId, initialSymbol]);

  const riskBadge = (level: ImpactResponse['risk_level']) => {
    const styles: Record<string, string> = {
      low: 'bg-emerald-500/10 text-emerald-300 border-emerald-500/30',
      medium: 'bg-amber-500/10 text-amber-300 border-amber-500/30',
      high: 'bg-orange-500/10 text-orange-300 border-orange-500/30',
      critical: 'bg-rose-500/10 text-rose-300 border-rose-500/30',
    };
    return styles[level] || styles.low;
  };

  return (
    <div className="p-6 max-w-7xl mx-auto space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold tracking-tight text-[#f2f4f7]">Impact Analysis</h1>
          <p className="text-[13px] text-[#98a2b3] mt-1">
            Select a function, method, or class to compute direct callers, indirect dependents, and affected files via graph traversal.
          </p>
        </div>
        <RepoSelector repos={repos} value={activeRepoId} onChange={onSelectRepo} />
      </div>

      <div className="rounded-lg border border-[#222733] bg-[#11141a] p-4 space-y-3">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            runAnalysis();
          }}
          className="flex flex-wrap items-center gap-2.5"
        >
          <div className="relative flex-1 min-w-[220px]">
            <Search className="w-4 h-4 text-[#667085] absolute left-3 top-2.5" />
            <input
              type="text"
              placeholder="Enter function or class name (e.g. authenticateUser)..."
              value={symbolQuery}
              onChange={(e) => setSymbolQuery(e.target.value)}
              className="w-full bg-[#141821] border border-[#283040] rounded-md pl-9 pr-3 py-2 text-[13px] text-[#e6e9ef] outline-none focus:border-indigo-500"
            />
          </div>
          <select
            value={maxDepth}
            onChange={(e) => setMaxDepth(Number(e.target.value))}
            className="bg-[#141821] border border-[#283040] rounded-md px-3 py-2 text-[13px] text-[#e6e9ef]"
          >
            <option value={2}>Depth: 2 hops</option>
            <option value={3}>Depth: 3 hops</option>
            <option value={4}>Depth: 4 hops</option>
            <option value={5}>Depth: 5 hops</option>
          </select>
          <button
            type="submit"
            disabled={!activeRepoId || !symbolQuery.trim() || loading}
            className="px-4 py-2 rounded-md bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 text-white text-[13px] font-medium inline-flex items-center gap-1.5 cursor-pointer"
          >
            {loading ? <Loader2 className="w-4 h-4 animate-spin" /> : <Activity className="w-4 h-4" />}
            Analyze
          </button>
        </form>

        {symbols.length > 0 && (
          <div className="flex flex-wrap gap-1.5 max-h-24 overflow-y-auto pt-1">
            {symbols.slice(0, 24).map((s, idx) => (
              <button
                key={`${s.qualified_name || s.name}-${idx}`}
                type="button"
                onClick={() => {
                  setSymbolQuery(s.name);
                  runAnalysis(s.name);
                }}
                className="px-2 py-0.5 rounded bg-[#161b25] hover:bg-[#1f2634] border border-[#262f42] font-mono text-[11px] text-[#cfd6e3] cursor-pointer"
              >
                <span className="text-indigo-400 mr-1">{s.kind[0]}</span>
                {s.name}
              </button>
            ))}
          </div>
        )}
      </div>

      {err && <div className="p-3 rounded border border-rose-500/30 bg-rose-500/10 text-[13px] text-rose-200">{err}</div>}

      {impact && (
        <div className="space-y-4">
          <div className="rounded-lg border border-[#222733] bg-[#11141a] p-5 flex flex-wrap items-center justify-between gap-4">
            <div className="space-y-1 flex-1 min-w-[260px]">
              <div className="flex items-center gap-2">
                <span className="text-[15px] font-semibold text-[#f2f4f7] font-mono">{impact.target_node.name}</span>
                <span className={`px-2 py-0.5 rounded border text-[10.5px] font-mono uppercase ${riskBadge(impact.risk_level)}`}>
                  {impact.risk_level} risk · {impact.risk_score}/100
                </span>
              </div>
              <p className="text-[13px] text-[#cfd6e3]">{impact.summary}</p>
            </div>
            <div className="flex gap-5 font-mono text-center">
              <div>
                <div className="text-xl font-semibold text-[#f2f4f7]">{impact.direct_callers.length}</div>
                <div className="text-[10.5px] text-[#667085]">Direct</div>
              </div>
              <div>
                <div className="text-xl font-semibold text-[#f2f4f7]">{impact.indirect_dependents.length}</div>
                <div className="text-[10.5px] text-[#667085]">Indirect</div>
              </div>
              <div>
                <div className="text-xl font-semibold text-[#f2f4f7]">{impact.affected_files.length}</div>
                <div className="text-[10.5px] text-[#667085]">Files</div>
              </div>
            </div>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-4 gap-4">
            {[
              { title: 'Direct Callers', items: impact.direct_callers },
              { title: 'Indirect Dependents', items: impact.indirect_dependents },
              { title: 'Imported Modules', items: impact.imported_modules },
              { title: 'Related Classes', items: impact.related_classes },
            ].map((col) => (
              <div key={col.title} className="rounded-lg border border-[#222733] bg-[#11141a] p-4">
                <h3 className="text-[12.5px] font-semibold text-[#f2f4f7] mb-2">
                  {col.title} ({col.items.length})
                </h3>
                {col.items.length === 0 ? (
                  <div className="text-[12px] text-[#667085]">None found</div>
                ) : (
                  <ul className="space-y-1.5 max-h-48 overflow-y-auto">
                    {col.items.map((n) => (
                      <li key={n.id} className="text-[11.5px] font-mono bg-[#0e1117] border border-[#1d2330] rounded px-2 py-1">
                        <div className="text-[#e6e9ef] truncate">{n.name}</div>
                        {n.file_path && <div className="text-[10px] text-[#667085] truncate">{n.file_path}</div>}
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            ))}
          </div>

          {impact.affected_files.length > 0 && (
            <div className="rounded-lg border border-[#222733] bg-[#11141a] p-4">
              <h3 className="text-[13px] font-semibold text-[#f2f4f7] mb-2">
                Potentially Affected Files ({impact.affected_files.length})
              </h3>
              <div className="flex flex-wrap gap-1.5">
                {impact.affected_files.map((fp) => (
                  <span key={fp} className="px-2 py-1 rounded bg-[#141821] border border-[#252d3e] font-mono text-[11px] text-indigo-300">
                    {fp}
                  </span>
                ))}
              </div>
            </div>
          )}

          {impact.subgraph.nodes.length > 0 && (
            <div className="space-y-2">
              <h3 className="text-[13.5px] font-semibold text-[#f2f4f7]">Dependency Subgraph</h3>
              <GraphCanvas
                nodes={impact.subgraph.nodes}
                edges={impact.subgraph.edges}
                highlightId={impact.target_node.id}
                height={420}
              />
            </div>
          )}
        </div>
      )}
    </div>
  );
}

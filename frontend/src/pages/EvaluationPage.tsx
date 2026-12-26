import { useEffect, useState } from 'react';
import { BarChart3, Loader2, Play } from 'lucide-react';
import { Bar, BarChart, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { RepoSelector } from '../components/Common';
import { api } from '../services/api';
import type { EvalRunResponse, Repository } from '../types';

export function EvaluationPage({
  repos,
  selectedRepoId,
  onSelectRepo,
}: {
  repos: Repository[];
  selectedRepoId: string;
  onSelectRepo: (id: string) => void;
}) {
  const indexed = repos.filter((r) => r.status === 'completed');
  const activeRepoId = indexed.some((r) => r.id === selectedRepoId)
    ? selectedRepoId
    : indexed[0]?.id || '';

  const [runs, setRuns] = useState<EvalRunResponse[]>([]);
  const [topK, setTopK] = useState(5);
  const [useReranking, setUseReranking] = useState(true);
  const [useGraph, setUseGraph] = useState(true);
  const [loading, setLoading] = useState(false);
  const [err, setErr] = useState('');

  useEffect(() => {
    if (!activeRepoId) {
      setRuns([]);
      return;
    }
    api.listEvalRuns(activeRepoId).then(setRuns).catch(() => {});
  }, [activeRepoId]);

  const executeEval = async () => {
    if (!activeRepoId) return;
    setLoading(true);
    setErr('');
    try {
      const res = await api.runEvaluation({
        repo_id: activeRepoId,
        top_k: topK,
        use_reranking: useReranking,
        use_graph: useGraph,
        compare_reranking: true,
      });
      setRuns((prev) => [res, ...prev]);
    } catch (e: any) {
      setErr(e.message || 'Evaluation failed');
    } finally {
      setLoading(false);
    }
  };

  const latest = runs[0] || null;
  const chartData = latest
    ? [
        {
          metric: `Precision@${latest.top_k}`,
          active: latest.precision_at_k,
          baseline: latest.baseline?.precision_at_k ?? 0,
        },
        {
          metric: `Recall@${latest.top_k}`,
          active: latest.recall_at_k,
          baseline: latest.baseline?.recall_at_k ?? 0,
        },
        {
          metric: 'MRR',
          active: latest.mrr,
          baseline: latest.baseline?.mrr ?? 0,
        },
        {
          metric: 'Context Rel',
          active: latest.context_relevance ?? 0,
          baseline: latest.baseline?.context_relevance ?? 0,
        },
      ]
    : [];

  return (
    <div className="p-6 max-w-7xl mx-auto space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold tracking-tight text-[#f2f4f7]">RAG Evaluation</h1>
          <p className="text-[13px] text-[#98a2b3] mt-1">
            Measures real Precision@K, Recall@K, MRR, and context relevance on symbol-grounded queries derived from your repository.
          </p>
        </div>
        <RepoSelector repos={repos} value={activeRepoId} onChange={onSelectRepo} />
      </div>

      <div className="rounded-lg border border-[#222733] bg-[#11141a] p-4 flex flex-wrap items-center justify-between gap-4">
        <div className="flex flex-wrap items-center gap-4 text-[13px] text-[#cfd6e3]">
          <label className="flex items-center gap-2">
            <span>Top-K:</span>
            <select
              value={topK}
              onChange={(e) => setTopK(Number(e.target.value))}
              className="bg-[#141821] border border-[#283040] rounded px-2 py-1 text-[12.5px]"
            >
              {[3, 5, 8, 10].map((k) => (
                <option key={k} value={k}>{k}</option>
              ))}
            </select>
          </label>
          <label className="flex items-center gap-2 cursor-pointer">
            <input type="checkbox" checked={useReranking} onChange={(e) => setUseReranking(e.target.checked)} className="accent-indigo-500" />
            Reranking Enabled
          </label>
          <label className="flex items-center gap-2 cursor-pointer">
            <input type="checkbox" checked={useGraph} onChange={(e) => setUseGraph(e.target.checked)} className="accent-indigo-500" />
            GraphRAG Expansion
          </label>
        </div>
        <button
          onClick={executeEval}
          disabled={!activeRepoId || loading}
          className="px-4 py-2 rounded-md bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 text-white text-[13px] font-medium inline-flex items-center gap-2 cursor-pointer"
        >
          {loading ? <Loader2 className="w-4 h-4 animate-spin" /> : <Play className="w-4 h-4" />}
          Run Real Evaluation
        </button>
      </div>

      {err && <div className="p-3 rounded border border-rose-500/30 bg-rose-500/10 text-[13px] text-rose-200">{err}</div>}

      {latest ? (
        <>
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
            {[
              { label: `Precision@${latest.top_k}`, val: latest.precision_at_k },
              { label: `Recall@${latest.top_k}`, val: latest.recall_at_k },
              { label: 'MRR', val: latest.mrr },
              { label: 'Context Relevance', val: latest.context_relevance ?? 0 },
            ].map((m) => (
              <div key={m.label} className="rounded-lg border border-[#222733] bg-[#11141a] p-4">
                <div className="text-[12px] text-[#98a2b3]">{m.label}</div>
                <div className="mt-2 text-2xl font-mono font-semibold text-[#f2f4f7]">
                  {(m.val * 100).toFixed(1)}%
                </div>
              </div>
            ))}
          </div>

          <div className="rounded-lg border border-[#222733] bg-[#11141a] p-5">
            <div className="flex items-center justify-between mb-4">
              <h2 className="text-[14px] font-semibold text-[#f2f4f7] flex items-center gap-2">
                <BarChart3 className="w-4 h-4 text-indigo-400" />
                Reranking Comparison ({latest.use_reranking ? 'Reranked vs No-Rerank' : 'No-Rerank vs Reranked'})
              </h2>
              <span className="text-[11px] font-mono text-[#667085]">
                dataset={latest.dataset_source} · {latest.per_case.length} queries
              </span>
            </div>
            <div className="h-64">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={chartData}>
                  <XAxis dataKey="metric" tick={{ fill: '#98a2b3', fontSize: 12 }} axisLine={false} tickLine={false} />
                  <YAxis domain={[0, 1]} tick={{ fill: '#667085', fontSize: 11 }} axisLine={false} tickLine={false} />
                  <Tooltip
                    contentStyle={{ background: '#161a22', border: '1px solid #2b3242', borderRadius: 6, fontSize: 12 }}
                  />
                  <Legend wrapperStyle={{ fontSize: 12 }} />
                  <Bar
                    name={latest.use_reranking ? 'With Reranking' : 'Without Reranking'}
                    dataKey="active"
                    fill="#6366f1"
                    radius={[4, 4, 0, 0]}
                  />
                  <Bar
                    name={latest.baseline?.use_reranking ? 'With Reranking' : 'Without Reranking'}
                    dataKey="baseline"
                    fill="#3f4759"
                    radius={[4, 4, 0, 0]}
                  />
                </BarChart>
              </ResponsiveContainer>
            </div>
            <p className="text-[11.5px] text-[#667085] mt-3">
              Metrics are computed directly from actual hybrid retrieval runs on this repository — zero fabricated numbers.
              LLM-as-judge faithfulness & answer relevance via RAGAS require optional <code className="font-mono">ragas</code> installation and a configured LLM key.
            </p>
          </div>

          <div className="rounded-lg border border-[#222733] bg-[#11141a] overflow-hidden">
            <div className="px-4 py-3 border-b border-[#222733] text-[13.5px] font-semibold text-[#f2f4f7]">
              Per-Query Retrieval Breakdown
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-[12px]">
                <thead className="bg-[#0e1117] text-[#98a2b3] border-b border-[#222733]">
                  <tr>
                    <th className="px-4 py-2.5 font-medium">Question</th>
                    <th className="px-4 py-2.5 font-medium">Expected File</th>
                    <th className="px-4 py-2.5 font-medium">Top Retrieved</th>
                    <th className="px-4 py-2.5 font-medium">RR</th>
                    <th className="px-4 py-2.5 font-medium">R@K</th>
                    <th className="px-4 py-2.5 font-medium">Latency</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#1c222e]">
                  {latest.per_case.map((c, i) => (
                    <tr key={i} className="hover:bg-[#141821]">
                      <td className="px-4 py-2.5 text-[#e6e9ef] max-w-xs">{c.question}</td>
                      <td className="px-4 py-2.5 font-mono text-indigo-300">{c.expected_files.join(', ')}</td>
                      <td className="px-4 py-2.5 font-mono text-[#cfd6e3]">{c.retrieved_files[0] || '—'}</td>
                      <td className="px-4 py-2.5 font-mono">{c.reciprocal_rank.toFixed(2)}</td>
                      <td className="px-4 py-2.5 font-mono">{c.recall_at_k.toFixed(2)}</td>
                      <td className="px-4 py-2.5 font-mono text-[#667085]">{c.latency_ms}ms</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </>
      ) : (
        <div className="p-12 rounded-lg border border-dashed border-[#272f40] text-center text-[13px] text-[#667085]">
          {activeRepoId ? 'Click "Run Real Evaluation" to benchmark retrieval accuracy on this repository.' : 'Select an indexed repository first.'}
        </div>
      )}
    </div>
  );
}

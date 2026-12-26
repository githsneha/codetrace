import { useState } from 'react';
import { AlertTriangle, Bug, FileCode2, GitCommitHorizontal, Loader2, Network } from 'lucide-react';
import { RepoSelector } from '../components/Common';
import { api } from '../services/api';
import type { BugInvestigationResponse, Repository } from '../types';

export function BugInvestigationPage({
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

  const [errorText, setErrorText] = useState('');
  const [description, setDescription] = useState('');
  const [includeGh, setIncludeGh] = useState(true);
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState<BugInvestigationResponse | null>(null);
  const [err, setErr] = useState('');

  const investigate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeRepoId || !errorText.trim()) return;
    setLoading(true);
    setErr('');
    try {
      const res = await api.investigateBug({
        repo_id: activeRepoId,
        error_text: errorText.trim(),
        description: description.trim(),
        include_github_context: includeGh,
      });
      setResult(res);
    } catch (ex: any) {
      setErr(ex.message || 'Investigation failed');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="p-6 max-w-6xl mx-auto space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold tracking-tight text-[#f2f4f7]">Bug Investigation Mode</h1>
          <p className="text-[13px] text-[#98a2b3] mt-1">
            Paste error messages, exceptions, or stack traces to identify possible root causes backed by source code and graph traces.
          </p>
        </div>
        <RepoSelector repos={repos} value={activeRepoId} onChange={onSelectRepo} />
      </div>

      <form onSubmit={investigate} className="rounded-lg border border-[#222733] bg-[#11141a] p-5 space-y-4">
        <div>
          <label className="block text-[12px] font-medium text-[#cfd6e3] mb-1.5">
            Error Message / Stack Trace / Exception Log
          </label>
          <textarea
            rows={7}
            placeholder={'Traceback (most recent call last):\n  File "auth/password_reset.py", line 42, in reset_password\n    validate_token(token)\nValueError: Token signature expired'}
            value={errorText}
            onChange={(e) => setErrorText(e.target.value)}
            className="w-full rounded-md bg-[#0e1117] border border-[#283040] px-3 py-2.5 font-mono text-[12.5px] text-[#e6e9ef] outline-none focus:border-indigo-500"
          />
        </div>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-3 items-end">
          <div className="md:col-span-2">
            <label className="block text-[12px] font-medium text-[#cfd6e3] mb-1.5">
              Optional Context / Steps to Reproduce
            </label>
            <input
              type="text"
              placeholder="Happens when a user submits the password reset form after 15 minutes..."
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              className="w-full rounded-md bg-[#0e1117] border border-[#283040] px-3 py-2 text-[13px] text-[#e6e9ef] outline-none focus:border-indigo-500"
            />
          </div>
          <button
            type="submit"
            disabled={!activeRepoId || !errorText.trim() || loading}
            className="h-[38px] inline-flex items-center justify-center gap-2 rounded-md bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 text-white text-[13px] font-medium cursor-pointer"
          >
            {loading ? <Loader2 className="w-4 h-4 animate-spin" /> : <Bug className="w-4 h-4" />}
            Investigate Error
          </button>
        </div>

        <div className="flex items-center justify-between text-[12px] text-[#98a2b3]">
          <label className="flex items-center gap-2 cursor-pointer">
            <input
              type="checkbox"
              checked={includeGh}
              onChange={(e) => setIncludeGh(e.target.checked)}
              className="accent-indigo-500"
            />
            Include GitHub commits, PRs & issues context when available
          </label>
          <span className="text-[11px] text-[#667085]">Read-only analysis · never modifies repository files</span>
        </div>
      </form>

      {err && (
        <div className="rounded-md border border-rose-500/30 bg-rose-500/10 p-3 text-[13px] text-rose-200">{err}</div>
      )}

      {result && (
        <div className="space-y-5">
          {/* Summary */}
          <div className="rounded-lg border border-[#222733] bg-[#11141a] p-5 space-y-2">
            <div className="flex items-center justify-between">
              <h2 className="text-[14px] font-semibold text-[#f2f4f7]">Investigation Summary</h2>
              <span className="text-[11px] font-mono text-[#667085]">
                model={result.model_used} · {result.latency_ms}ms
              </span>
            </div>
            <p className="text-[13.5px] text-[#cfd6e3] leading-relaxed">{result.summary}</p>
            {result.parsed_error.frames.length > 0 && (
              <div className="pt-2 flex flex-wrap gap-1.5">
                {result.parsed_error.frames.map((f, i) => (
                  <span key={i} className="px-2 py-0.5 rounded bg-[#181e29] border border-[#263044] font-mono text-[11px] text-indigo-300">
                    {f.file}:{f.line}{f.symbol ? ` (${f.symbol})` : ''}
                  </span>
                ))}
              </div>
            )}
          </div>

          {/* Hypotheses */}
          <div className="rounded-lg border border-[#222733] bg-[#11141a] p-5 space-y-3">
            <div className="flex items-center justify-between">
              <h2 className="text-[14px] font-semibold text-[#f2f4f7]">Root-Cause Hypotheses</h2>
              <span className="inline-flex items-center gap-1 text-[11px] text-amber-300">
                <AlertTriangle className="w-3.5 h-3.5" /> Possibilities only — not confirmed bugs
              </span>
            </div>
            {result.hypotheses.length === 0 ? (
              <p className="text-[13px] text-[#667085]">No structured hypotheses generated. Review matched code snippets below.</p>
            ) : (
              <div className="space-y-3">
                {result.hypotheses.map((h, i) => (
                  <div key={i} className="p-4 rounded-md border border-[#242b3b] bg-[#0e1117]">
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-[13.5px] font-medium text-[#f2f4f7]">{h.title}</span>
                      <span className={`text-[10.5px] font-mono uppercase px-2 py-0.5 rounded border ${
                        h.confidence === 'high'
                          ? 'bg-rose-500/10 text-rose-300 border-rose-500/30'
                          : h.confidence === 'medium'
                          ? 'bg-amber-500/10 text-amber-300 border-amber-500/30'
                          : 'bg-zinc-500/10 text-zinc-300 border-zinc-500/30'
                      }`}>
                        {h.confidence} confidence
                      </span>
                    </div>
                    <p className="text-[13px] text-[#cfd6e3] mt-1.5 leading-relaxed">{h.explanation}</p>
                    {h.evidence_files.length > 0 && (
                      <div className="mt-2 flex flex-wrap gap-1.5">
                        {h.evidence_files.map((ef) => (
                          <span key={ef} className="px-2 py-0.5 rounded bg-[#161c28] font-mono text-[11px] text-indigo-300">
                            {ef}
                          </span>
                        ))}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            {/* Debugging steps */}
            <div className="rounded-lg border border-[#222733] bg-[#11141a] p-5">
              <h2 className="text-[14px] font-semibold text-[#f2f4f7] mb-3">Suggested Debugging Steps</h2>
              <ol className="list-decimal pl-5 space-y-2 text-[13px] text-[#cfd6e3]">
                {result.debugging_steps.map((s, i) => (
                  <li key={i}>{s}</li>
                ))}
              </ol>
            </div>

            {/* Graph traces & GitHub context */}
            <div className="rounded-lg border border-[#222733] bg-[#11141a] p-5 space-y-4">
              <div>
                <h2 className="text-[14px] font-semibold text-[#f2f4f7] flex items-center gap-2 mb-2">
                  <Network className="w-4 h-4 text-emerald-400" /> Graph Dependency Traces
                </h2>
                {result.graph_traces.length === 0 ? (
                  <p className="text-[12.5px] text-[#667085]">No cross-file graph traces found.</p>
                ) : (
                  <div className="space-y-1 font-mono text-[11px] text-[#cfd6e3] max-h-40 overflow-y-auto">
                    {result.graph_traces.map((t, i) => (
                      <div key={i} className="truncate">{t}</div>
                    ))}
                  </div>
                )}
              </div>
              {result.github_context_used.length > 0 && (
                <div>
                  <h3 className="text-[12.5px] font-semibold text-[#f2f4f7] flex items-center gap-2 mb-2">
                    <GitCommitHorizontal className="w-4 h-4 text-indigo-400" /> GitHub Context
                  </h3>
                  <div className="space-y-1 text-[12px] text-[#cfd6e3]">
                    {result.github_context_used.map((g, i) => (
                      <div key={i} className="truncate">
                        <span className="font-mono text-[10.5px] uppercase text-indigo-300 mr-1.5">[{g.type}]</span>
                        {g.label}
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          </div>

          {/* Evidence snippets */}
          <div className="rounded-lg border border-[#222733] bg-[#11141a] p-5 space-y-3">
            <h2 className="text-[14px] font-semibold text-[#f2f4f7] flex items-center gap-2">
              <FileCode2 className="w-4 h-4 text-indigo-400" /> Supporting Source Evidence ({result.retrieved_chunks.length})
            </h2>
            <div className="space-y-2.5">
              {result.retrieved_chunks.map((c) => (
                <div key={c.chunk_id} className="rounded border border-[#222938] bg-[#0e1117] overflow-hidden">
                  <div className="px-3 py-1.5 border-b border-[#1d2330] flex items-center justify-between text-[11px] font-mono">
                    <span className="text-indigo-300">
                      {c.file_path}:{c.start_line}-{c.end_line} {c.symbol_name ? `· ${c.symbol_name}` : ''}
                    </span>
                    <span className="text-[#667085]">{c.source}</span>
                  </div>
                  <pre className="p-3 text-[11.5px] font-mono text-[#cfd6e3] overflow-x-auto max-h-48">
                    {c.content}
                  </pre>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

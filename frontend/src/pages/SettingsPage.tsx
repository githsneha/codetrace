import { useEffect, useState } from 'react';
import { CheckCircle2, Save, Server, ShieldCheck, XCircle } from 'lucide-react';
import { api } from '../services/api';
import type { SettingsView } from '../types';

function Badge({ ok, label }: { ok: boolean; label: string }) {
  return (
    <span
      className={`inline-flex items-center gap-1 px-2 py-0.5 rounded text-[11px] font-mono border ${
        ok
          ? 'bg-emerald-500/10 text-emerald-300 border-emerald-500/25'
          : 'bg-amber-500/10 text-amber-300 border-amber-500/25'
      }`}
    >
      {ok ? <CheckCircle2 className="w-3 h-3" /> : <XCircle className="w-3 h-3" />}
      {label}
    </span>
  );
}

export function SettingsPage({ onUpdated }: { onUpdated: () => void }) {
  const [settings, setSettings] = useState<SettingsView | null>(null);
  const [topK, setTopK] = useState(8);
  const [reranking, setReranking] = useState(true);
  const [rerankerProvider, setRerankerProvider] = useState<'auto' | 'cross_encoder' | 'heuristic'>('auto');
  const [geminiModel, setGeminiModel] = useState('gemini-3.5-flash-lite');
  const [saving, setSaving] = useState(false);
  const [savedMsg, setSavedMsg] = useState('');

  useEffect(() => {
    api.getSettings().then((s) => {
      setSettings(s);
      setTopK(s.top_k_final);
      setReranking(s.enable_reranking);
      setRerankerProvider(s.reranker_provider as any);
      setGeminiModel(s.gemini_model);
    });
  }, []);

  const save = async () => {
    setSaving(true);
    setSavedMsg('');
    try {
      const updated = await api.updateSettings({
        top_k_final: topK,
        enable_reranking: reranking,
        reranker_provider: rerankerProvider,
        gemini_model: geminiModel,
      });
      setSettings(updated);
      setSavedMsg('Runtime settings saved.');
      onUpdated();
    } finally {
      setSaving(false);
    }
  };

  if (!settings) {
    return <div className="p-6 text-[13px] text-[#98a2b3]">Loading settings...</div>;
  }

  return (
    <div className="p-6 max-w-5xl mx-auto space-y-6">
      <div>
        <h1 className="text-xl font-semibold tracking-tight text-[#f2f4f7]">Settings & Provider Status</h1>
        <p className="text-[13px] text-[#98a2b3] mt-1">
          Inspect live database backends, AST parsers, and AI provider status. API keys are managed securely via environment variables (<code className="font-mono">.env</code>).
        </p>
      </div>

      {/* Infrastructure Status */}
      <div className="rounded-lg border border-[#222733] bg-[#11141a] p-5 space-y-4">
        <h2 className="text-[14px] font-semibold text-[#f2f4f7] flex items-center gap-2">
          <Server className="w-4 h-4 text-indigo-400" /> Connected Infrastructure
        </h2>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-[12.5px]">
          <div className="p-3 rounded border border-[#1f2634] bg-[#0e1117] flex items-center justify-between">
            <div>
              <div className="text-[#98a2b3] text-[11px]">Vector Database (Qdrant)</div>
              <div className="font-mono text-[#e6e9ef] mt-0.5">{settings.qdrant_url}</div>
            </div>
            <Badge ok={settings.qdrant_healthy} label={settings.qdrant_mode} />
          </div>
          <div className="p-3 rounded border border-[#1f2634] bg-[#0e1117] flex items-center justify-between">
            <div>
              <div className="text-[#98a2b3] text-[11px]">Knowledge Graph</div>
              <div className="font-mono text-[#e6e9ef] mt-0.5">{settings.neo4j_uri}</div>
            </div>
            <Badge
              ok={settings.active_graph_backend === 'neo4j'}
              label={settings.active_graph_backend === 'neo4j' ? 'Neo4j live' : 'SQLite fallback'}
            />
          </div>
          <div className="p-3 rounded border border-[#1f2634] bg-[#0e1117] flex items-center justify-between">
            <div>
              <div className="text-[#98a2b3] text-[11px]">LLM Provider ({settings.llm_provider})</div>
              <div className="font-mono text-[#e6e9ef] mt-0.5">{settings.gemini_model}</div>
            </div>
            <Badge ok={settings.llm_configured} label={settings.llm_configured ? 'Key set' : 'Key missing'} />
          </div>
          <div className="p-3 rounded border border-[#1f2634] bg-[#0e1117] flex items-center justify-between">
            <div>
              <div className="text-[#98a2b3] text-[11px]">Embeddings ({settings.active_embedding_provider})</div>
              <div className="font-mono text-[#e6e9ef] mt-0.5 truncate max-w-[230px]">
                {settings.active_embedding_model} ({settings.embedding_dimension}d)
              </div>
            </div>
            <Badge ok={true} label="active" />
          </div>
          <div className="p-3 rounded border border-[#1f2634] bg-[#0e1117] flex items-center justify-between">
            <div>
              <div className="text-[#98a2b3] text-[11px]">GitHub API Token</div>
              <div className="font-mono text-[#e6e9ef] mt-0.5">Optional for public repos</div>
            </div>
            <Badge ok={settings.github_token_configured} label={settings.github_token_configured ? 'Set' : 'Public mode'} />
          </div>
          <div className="p-3 rounded border border-[#1f2634] bg-[#0e1117] flex items-center justify-between">
            <div>
              <div className="text-[#98a2b3] text-[11px]">Security & Limits</div>
              <div className="font-mono text-[#e6e9ef] mt-0.5">
                {settings.max_upload_size_mb}MB ZIP · {settings.max_files_per_repo} files max
              </div>
            </div>
            <Badge ok={settings.session_isolation} label="Isolated" />
          </div>
        </div>

        <div>
          <div className="text-[11.5px] text-[#98a2b3] mb-1.5">Active AST Parsers</div>
          <div className="flex flex-wrap gap-1.5">
            {settings.available_parsers.map((p) => (
              <span key={p} className="px-2 py-0.5 rounded bg-[#151a24] border border-[#242c3c] font-mono text-[11px] text-indigo-300">
                {p}
              </span>
            ))}
          </div>
        </div>
      </div>

      {/* Runtime Retrieval Config */}
      <div className="rounded-lg border border-[#222733] bg-[#11141a] p-5 space-y-4">
        <h2 className="text-[14px] font-semibold text-[#f2f4f7]">Runtime Retrieval Configuration</h2>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-[13px]">
          <div>
            <label className="block text-[12px] text-[#98a2b3] mb-1">Default Top-K Results</label>
            <input
              type="number"
              min={1}
              max={30}
              value={topK}
              onChange={(e) => setTopK(Number(e.target.value))}
              className="w-full bg-[#0e1117] border border-[#283040] rounded-md px-3 py-1.5 text-[#e6e9ef]"
            />
          </div>
          <div>
            <label className="block text-[12px] text-[#98a2b3] mb-1">Reranker Provider</label>
            <select
              value={rerankerProvider}
              onChange={(e) => setRerankerProvider(e.target.value as any)}
              className="w-full bg-[#0e1117] border border-[#283040] rounded-md px-3 py-1.5 text-[#e6e9ef]"
            >
              <option value="auto">Auto (Cross-Encoder if installed, else Structural)</option>
              <option value="cross_encoder">Cross-Encoder (sentence-transformers)</option>
              <option value="heuristic">Code Structural Reranker</option>
            </select>
          </div>
          <div>
            <label className="block text-[12px] text-[#98a2b3] mb-1">Gemini Model</label>
            <input
              type="text"
              value={geminiModel}
              onChange={(e) => setGeminiModel(e.target.value)}
              className="w-full bg-[#0e1117] border border-[#283040] rounded-md px-3 py-1.5 font-mono text-[#e6e9ef]"
            />
          </div>
          <label className="flex items-center gap-2 pt-5 cursor-pointer text-[#cfd6e3]">
            <input
              type="checkbox"
              checked={reranking}
              onChange={(e) => setReranking(e.target.checked)}
              className="accent-indigo-500"
            />
            Enable reranking by default
          </label>
        </div>

        <div className="flex items-center gap-3">
          <button
            onClick={save}
            disabled={saving}
            className="px-4 py-1.5 rounded-md bg-indigo-600 hover:bg-indigo-500 text-white text-[13px] font-medium inline-flex items-center gap-1.5 cursor-pointer"
          >
            <Save className="w-3.5 h-3.5" /> {saving ? 'Saving...' : 'Save Changes'}
          </button>
          {savedMsg && <span className="text-[12.5px] text-emerald-300">{savedMsg}</span>}
        </div>
      </div>

      {/* Env guide */}
      <div className="rounded-lg border border-[#222733] bg-[#11141a] p-5 space-y-2.5">
        <h2 className="text-[14px] font-semibold text-[#f2f4f7] flex items-center gap-2">
          <ShieldCheck className="w-4 h-4 text-emerald-400" /> Configuring Credentials & Services (.env)
        </h2>
        <p className="text-[12.5px] text-[#98a2b3]">
          Secrets are never exposed to the browser or stored in code. Copy <code className="font-mono text-indigo-300">.env.example</code> to <code className="font-mono text-indigo-300">.env</code> and set:
        </p>
        <pre className="p-3 rounded-md bg-[#0e1117] border border-[#1f2634] font-mono text-[11.5px] text-[#cfd6e3] overflow-x-auto">{`GEMINI_API_KEY=your_google_ai_studio_key
GITHUB_TOKEN=optional_github_pat_for_higher_rate_limits
NEO4J_URI=bolt://localhost:7687
NEO4J_PASSWORD=codetrace_password
QDRANT_URL=http://localhost:6333  # leave empty for embedded disk storage`}</pre>
      </div>
    </div>
  );
}

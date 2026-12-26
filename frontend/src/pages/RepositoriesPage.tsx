import { useEffect, useState } from 'react';
import {
  FileCode2,
  FolderGit2,
  GitBranch,
  Loader2,
  RefreshCw,
  Search,
  Trash2,
  Upload,
} from 'lucide-react';
import { CodeViewer } from '../components/CodeViewer';
import { StatusBadge } from '../components/Common';
import { api } from '../services/api';
import type { FileContentResponse, FileEntry, Repository, SearchResponse } from '../types';

export function RepositoriesPage({
  repos,
  onRefresh,
  selectedRepoId,
  onSelectRepo,
}: {
  repos: Repository[];
  onRefresh: () => Promise<void>;
  selectedRepoId: string;
  onSelectRepo: (id: string) => void;
}) {
  const [zipFile, setZipFile] = useState<File | null>(null);
  const [zipName, setZipName] = useState('');
  const [ghUrl, setGhUrl] = useState('');
  const [ghBranch, setGhBranch] = useState('');
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState('');

  // Detail state
  const [activeTab, setActiveTab] = useState<'files' | 'search' | 'github'>('files');
  const [files, setFiles] = useState<FileEntry[]>([]);
  const [fileFilter, setFileFilter] = useState('');
  const [selectedFile, setSelectedFile] = useState<FileContentResponse | null>(null);
  const [searchQuery, setSearchQuery] = useState('');
  const [searchMode, setSearchMode] = useState<'hybrid' | 'vector' | 'bm25'>('hybrid');
  const [searchRes, setSearchRes] = useState<SearchResponse | null>(null);
  const [searching, setSearching] = useState(false);

  const activeRepo = repos.find((r) => r.id === selectedRepoId) || repos[0] || null;

  useEffect(() => {
    if (!activeRepo && repos.length > 0) {
      onSelectRepo(repos[0].id);
    }
  }, [repos, activeRepo, onSelectRepo]);

  // Poll indexing progress when any repo is queued/indexing
  useEffect(() => {
    const hasPending = repos.some((r) => r.status === 'queued' || r.status === 'indexing');
    if (!hasPending) return;
    const t = setInterval(() => {
      onRefresh().catch(() => {});
    }, 1500);
    return () => clearInterval(t);
  }, [repos, onRefresh]);

  useEffect(() => {
    if (!activeRepo || activeRepo.status !== 'completed') {
      setFiles([]);
      setSelectedFile(null);
      return;
    }
    api.listFiles(activeRepo.id, fileFilter || undefined).then(setFiles).catch(() => {});
  }, [activeRepo?.id, activeRepo?.status, fileFilter]);

  const handleZipUpload = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!zipFile) return;
    setError('');
    setUploading(true);
    try {
      const repo = await api.uploadZip(zipFile, zipName.trim() || undefined);
      setZipFile(null);
      setZipName('');
      await onRefresh();
      onSelectRepo(repo.id);
    } catch (err: any) {
      setError(err.message || 'ZIP upload failed');
    } finally {
      setUploading(false);
    }
  };

  const handleGitHub = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!ghUrl.trim()) return;
    setError('');
    setUploading(true);
    try {
      const repo = await api.ingestGitHub(ghUrl.trim(), ghBranch.trim() || undefined, true);
      setGhUrl('');
      setGhBranch('');
      await onRefresh();
      onSelectRepo(repo.id);
    } catch (err: any) {
      setError(err.message || 'GitHub ingestion failed');
    } finally {
      setUploading(false);
    }
  };

  const openFile = async (path: string) => {
    if (!activeRepo) return;
    try {
      const res = await api.getFile(activeRepo.id, path);
      setSelectedFile(res);
    } catch (err: any) {
      setError(err.message);
    }
  };

  const handleSearch = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeRepo || !searchQuery.trim()) return;
    setSearching(true);
    setError('');
    try {
      const res = await api.searchRepo(activeRepo.id, {
        query: searchQuery.trim(),
        mode: searchMode,
        top_k: 10,
        use_reranking: true,
        use_graph_expansion: true,
      });
      setSearchRes(res);
    } catch (err: any) {
      setError(err.message);
    } finally {
      setSearching(false);
    }
  };

  return (
    <div className="p-6 max-w-7xl mx-auto space-y-6">
      <div>
        <h1 className="text-xl font-semibold tracking-tight text-[#f2f4f7]">Repositories</h1>
        <p className="text-[13px] text-[#98a2b3] mt-1">
          Upload a project ZIP archive or connect a public GitHub repository to run AST parsing, Qdrant vector indexing, and Knowledge Graph construction.
        </p>
      </div>

      {error && (
        <div className="rounded-md border border-rose-500/30 bg-rose-500/10 px-4 py-2.5 text-[13px] text-rose-200 flex items-center justify-between">
          <span>{error}</span>
          <button onClick={() => setError('')} className="text-xs underline cursor-pointer">Dismiss</button>
        </div>
      )}

      {/* Ingestion forms */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <form onSubmit={handleZipUpload} className="rounded-lg border border-[#222733] bg-[#11141a] p-4 space-y-3">
          <div className="flex items-center gap-2 text-[13.5px] font-semibold text-[#f2f4f7]">
            <Upload className="w-4 h-4 text-indigo-400" /> Upload Project ZIP
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
            <input
              type="text"
              placeholder="Display name (optional)"
              value={zipName}
              onChange={(e) => setZipName(e.target.value)}
              className="bg-[#141821] border border-[#283040] rounded-md px-3 py-1.5 text-[13px] text-[#e6e9ef] outline-none focus:border-indigo-500"
            />
            <input
              type="file"
              accept=".zip"
              onChange={(e) => setZipFile(e.target.files?.[0] || null)}
              className="text-[12px] text-[#98a2b3] file:mr-2.5 file:py-1.5 file:px-3 file:rounded file:border-0 file:bg-[#1f2533] file:text-[#e6e9ef] file:text-[12px] file:cursor-pointer"
            />
          </div>
          <button
            type="submit"
            disabled={!zipFile || uploading}
            className="inline-flex items-center gap-2 px-3.5 py-1.5 rounded-md bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 text-white text-[13px] font-medium cursor-pointer"
          >
            {uploading ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Upload className="w-3.5 h-3.5" />}
            Upload & Index
          </button>
          <p className="text-[11px] text-[#667085]">
            Safely filters out node_modules, .git, venv, binaries, and .env secrets.
          </p>
        </form>

        <form onSubmit={handleGitHub} className="rounded-lg border border-[#222733] bg-[#11141a] p-4 space-y-3">
          <div className="flex items-center gap-2 text-[13.5px] font-semibold text-[#f2f4f7]">
            <GitBranch className="w-4 h-4 text-indigo-400" /> Connect Public GitHub Repository
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
            <input
              type="url"
              placeholder="https://github.com/owner/repo"
              value={ghUrl}
              onChange={(e) => setGhUrl(e.target.value)}
              className="sm:col-span-2 bg-[#141821] border border-[#283040] rounded-md px-3 py-1.5 text-[13px] text-[#e6e9ef] outline-none focus:border-indigo-500"
            />
            <input
              type="text"
              placeholder="Branch (auto)"
              value={ghBranch}
              onChange={(e) => setGhBranch(e.target.value)}
              className="bg-[#141821] border border-[#283040] rounded-md px-3 py-1.5 text-[13px] text-[#e6e9ef] outline-none focus:border-indigo-500"
            />
          </div>
          <button
            type="submit"
            disabled={!ghUrl.trim() || uploading}
            className="inline-flex items-center gap-2 px-3.5 py-1.5 rounded-md bg-[#1f2533] hover:bg-[#2a3245] border border-[#323c52] disabled:opacity-50 text-[#f2f4f7] text-[13px] font-medium cursor-pointer"
          >
            {uploading ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <GitBranch className="w-3.5 h-3.5" />}
            Clone & Index
          </button>
          <p className="text-[11px] text-[#667085]">
            Works without a token for public repos. Optional <code className="font-mono">GITHUB_TOKEN</code> boosts rate limits & metadata.
          </p>
        </form>
      </div>

      {/* Repository list */}
      <div className="rounded-lg border border-[#222733] bg-[#11141a] overflow-hidden">
        <div className="px-4 py-3 border-b border-[#222733] flex items-center justify-between">
          <h2 className="text-[13.5px] font-semibold text-[#f2f4f7]">Indexed & Connected ({repos.length})</h2>
          <button
            onClick={() => onRefresh()}
            className="inline-flex items-center gap-1.5 text-[12px] text-[#98a2b3] hover:text-[#f2f4f7] cursor-pointer"
          >
            <RefreshCw className="w-3.5 h-3.5" /> Refresh
          </button>
        </div>
        {repos.length === 0 ? (
          <div className="p-10 text-center text-[13px] text-[#667085]">
            <FolderGit2 className="w-7 h-7 mx-auto mb-2 text-[#475467]" />
            No repositories yet. Upload a ZIP file or connect a GitHub repository above.
          </div>
        ) : (
          <div className="divide-y divide-[#1d2330]">
            {repos.map((r) => (
              <div
                key={r.id}
                onClick={() => onSelectRepo(r.id)}
                className={`px-4 py-3 flex flex-wrap items-center justify-between gap-3 cursor-pointer transition-colors ${
                  activeRepo?.id === r.id ? 'bg-[#171c26]' : 'hover:bg-[#141821]'
                }`}
              >
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-2.5">
                    <span className="text-[13.5px] font-medium text-[#f2f4f7] truncate">{r.name}</span>
                    <StatusBadge status={r.status} />
                    <span className="text-[10px] font-mono uppercase px-1.5 py-0.5 rounded bg-[#1b202d] text-[#98a2b3]">
                      {r.source_type}
                    </span>
                  </div>
                  <div className="mt-1 flex flex-wrap items-center gap-3 text-[11.5px] text-[#667085] font-mono">
                    <span>{r.total_files} files</span>
                    <span>{r.total_chunks} chunks</span>
                    <span>{r.total_functions + r.total_classes} symbols</span>
                    <span>{r.graph_nodes} nodes / {r.graph_edges} edges</span>
                    {r.status === 'indexing' || r.status === 'queued' ? (
                      <span className="text-indigo-300">{r.stage} ({r.progress}%)</span>
                    ) : null}
                    {r.status === 'failed' && <span className="text-rose-300">{r.error_message}</span>}
                  </div>
                  {(r.status === 'indexing' || r.status === 'queued') && (
                    <div className="mt-2 h-1.5 w-full max-w-md bg-[#1e2430] rounded-full overflow-hidden">
                      <div
                        className="h-full bg-indigo-500 transition-all duration-300"
                        style={{ width: `${Math.max(4, r.progress)}%` }}
                      />
                    </div>
                  )}
                </div>
                <div className="flex items-center gap-1.5" onClick={(e) => e.stopPropagation()}>
                  <button
                    title="Re-index repository"
                    onClick={async () => {
                      await api.reindexRepo(r.id);
                      await onRefresh();
                    }}
                    className="p-1.5 rounded hover:bg-[#232a3a] text-[#98a2b3] hover:text-[#f2f4f7] cursor-pointer"
                  >
                    <RefreshCw className="w-4 h-4" />
                  </button>
                  <button
                    title="Delete repository"
                    onClick={async () => {
                      await api.deleteRepo(r.id);
                      await onRefresh();
                    }}
                    className="p-1.5 rounded hover:bg-rose-500/15 text-[#98a2b3] hover:text-rose-300 cursor-pointer"
                  >
                    <Trash2 className="w-4 h-4" />
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Selected repo explorer */}
      {activeRepo && activeRepo.status === 'completed' && (
        <div className="rounded-lg border border-[#222733] bg-[#11141a] overflow-hidden">
          <div className="px-4 py-2.5 border-b border-[#222733] flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-4">
              <span className="text-[13.5px] font-semibold text-[#f2f4f7]">{activeRepo.name}</span>
              <div className="flex items-center gap-1 text-[12px]">
                {[
                  { id: 'files', label: 'File Explorer' },
                  { id: 'search', label: 'Hybrid Code Search' },
                  { id: 'github', label: 'GitHub Context' },
                ].map((t) => (
                  <button
                    key={t.id}
                    onClick={() => setActiveTab(t.id as any)}
                    className={`px-2.5 py-1 rounded cursor-pointer ${
                      activeTab === t.id
                        ? 'bg-[#1f2636] text-[#f2f4f7]'
                        : 'text-[#98a2b3] hover:text-[#e6e9ef]'
                    }`}
                  >
                    {t.label}
                  </button>
                ))}
              </div>
            </div>
            <div className="flex items-center gap-2 text-[11px] font-mono text-[#667085]">
              <span>{activeRepo.embedding_model || 'embeddings'}</span>
              <span>·</span>
              <span>{activeRepo.graph_backend}</span>
            </div>
          </div>

          {activeTab === 'files' && (
            <div className="grid grid-cols-1 lg:grid-cols-12 h-[520px]">
              <div className="lg:col-span-4 border-r border-[#222733] flex flex-col min-h-0">
                <div className="p-2.5 border-b border-[#222733]">
                  <input
                    type="text"
                    placeholder="Filter files..."
                    value={fileFilter}
                    onChange={(e) => setFileFilter(e.target.value)}
                    className="w-full bg-[#141821] border border-[#283040] rounded px-2.5 py-1 text-[12px] text-[#e6e9ef] outline-none focus:border-indigo-500"
                  />
                </div>
                <div className="flex-1 overflow-y-auto divide-y divide-[#1a1f2b]">
                  {files.map((f) => (
                    <button
                      key={f.id}
                      onClick={() => openFile(f.path)}
                      className={`w-full text-left px-3 py-2 flex items-center justify-between gap-2 text-[12px] cursor-pointer ${
                        selectedFile?.path === f.path ? 'bg-indigo-500/15 text-indigo-200' : 'hover:bg-[#161b25] text-[#cfd6e3]'
                      }`}
                    >
                      <span className="flex items-center gap-2 min-w-0">
                        <FileCode2 className="w-3.5 h-3.5 text-[#667085] shrink-0" />
                        <span className="font-mono truncate">{f.path}</span>
                      </span>
                      <span className="text-[10px] font-mono text-[#667085] shrink-0">{f.line_count}L</span>
                    </button>
                  ))}
                </div>
              </div>
              <div className="lg:col-span-8 flex flex-col min-h-0">
                {selectedFile ? (
                  <>
                    <div className="px-3 py-2 border-b border-[#222733] bg-[#0e1117] flex items-center justify-between text-[12px]">
                      <span className="font-mono text-[#e6e9ef] truncate">{selectedFile.path}</span>
                      <span className="text-[#667085] font-mono shrink-0">
                        {selectedFile.language} · {selectedFile.line_count} lines · {selectedFile.symbols.length} symbols
                      </span>
                    </div>
                    <div className="flex-1 min-h-0">
                      <CodeViewer code={selectedFile.content} language={selectedFile.language} />
                    </div>
                  </>
                ) : (
                  <div className="flex-1 flex items-center justify-center text-[13px] text-[#667085]">
                    Select a file to inspect source code in Monaco Editor.
                  </div>
                )}
              </div>
            </div>
          )}

          {activeTab === 'search' && (
            <div className="p-4 space-y-4">
              <form onSubmit={handleSearch} className="flex flex-wrap gap-2">
                <div className="relative flex-1 min-w-[240px]">
                  <Search className="w-4 h-4 text-[#667085] absolute left-3 top-2.5" />
                  <input
                    type="text"
                    placeholder="Search code semantically or by identifier (e.g. authenticateUser, password reset)..."
                    value={searchQuery}
                    onChange={(e) => setSearchQuery(e.target.value)}
                    className="w-full bg-[#141821] border border-[#283040] rounded-md pl-9 pr-3 py-2 text-[13px] text-[#e6e9ef] outline-none focus:border-indigo-500"
                  />
                </div>
                <select
                  value={searchMode}
                  onChange={(e) => setSearchMode(e.target.value as any)}
                  className="bg-[#141821] border border-[#283040] rounded-md px-3 py-2 text-[13px] text-[#e6e9ef]"
                >
                  <option value="hybrid">Hybrid (RRF + Rerank)</option>
                  <option value="vector">Vector (Qdrant)</option>
                  <option value="bm25">Keyword (BM25)</option>
                </select>
                <button
                  type="submit"
                  disabled={searching}
                  className="px-4 py-2 rounded-md bg-indigo-600 hover:bg-indigo-500 text-white text-[13px] font-medium cursor-pointer"
                >
                  {searching ? 'Searching...' : 'Search'}
                </button>
              </form>

              {searchRes && (
                <div className="space-y-3">
                  <div className="text-[11.5px] font-mono text-[#667085]">
                    {searchRes.results.length} results · mode={searchRes.mode} · reranker={searchRes.reranker_used} · {searchRes.latency_ms}ms
                  </div>
                  {searchRes.results.map((r) => (
                    <div key={r.chunk_id} className="rounded-md border border-[#222733] bg-[#0e1117] overflow-hidden">
                      <div className="px-3 py-1.5 border-b border-[#1d2330] flex flex-wrap items-center justify-between gap-2 text-[11.5px] font-mono">
                        <span className="text-indigo-300">
                          {r.file_path}:{r.start_line}-{r.end_line}
                          {r.symbol_name ? ` · ${r.symbol_name}` : ''}
                        </span>
                        <span className="text-[#98a2b3]">
                          src={r.source} · vec={r.vector_score.toFixed(3)} · bm25={r.bm25_score.toFixed(2)} · score={r.final_score.toFixed(3)}
                        </span>
                      </div>
                      <pre className="p-3 text-[11.5px] font-mono text-[#cfd6e3] overflow-x-auto max-h-56">
                        {r.content}
                      </pre>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}

          {activeTab === 'github' && (
            <div className="p-4 grid grid-cols-1 md:grid-cols-3 gap-4 text-[12.5px]">
              <div>
                <h3 className="font-semibold text-[#f2f4f7] mb-2">Recent Commits</h3>
                {(activeRepo.github_meta?.commits || []).length === 0 ? (
                  <p className="text-[#667085]">No GitHub commit data available for this repository.</p>
                ) : (
                  <ul className="space-y-2">
                    {activeRepo.github_meta.commits.map((c: any) => (
                      <li key={c.sha} className="p-2 rounded bg-[#141821] border border-[#1f2634]">
                        <div className="font-mono text-[11px] text-indigo-300">{c.sha}</div>
                        <div className="text-[#e6e9ef] mt-0.5">{c.message}</div>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
              <div>
                <h3 className="font-semibold text-[#f2f4f7] mb-2">Pull Requests</h3>
                {(activeRepo.github_meta?.pull_requests || []).length === 0 ? (
                  <p className="text-[#667085]">No pull request metadata fetched.</p>
                ) : (
                  <ul className="space-y-2">
                    {activeRepo.github_meta.pull_requests.map((pr: any) => (
                      <li key={pr.number} className="p-2 rounded bg-[#141821] border border-[#1f2634]">
                        <div className="font-mono text-[11px] text-emerald-300">#{pr.number} · {pr.state}</div>
                        <div className="text-[#e6e9ef] mt-0.5">{pr.title}</div>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
              <div>
                <h3 className="font-semibold text-[#f2f4f7] mb-2">Issues</h3>
                {(activeRepo.github_meta?.issues || []).length === 0 ? (
                  <p className="text-[#667085]">No issue metadata fetched.</p>
                ) : (
                  <ul className="space-y-2">
                    {activeRepo.github_meta.issues.map((iss: any) => (
                      <li key={iss.number} className="p-2 rounded bg-[#141821] border border-[#1f2634]">
                        <div className="font-mono text-[11px] text-amber-300">#{iss.number} · {iss.state}</div>
                        <div className="text-[#e6e9ef] mt-0.5">{iss.title}</div>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

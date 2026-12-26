import {
  Activity,
  AlertTriangle,
  ArrowRight,
  Bot,
  Code2,
  FolderGit2,
  GitFork,
  Layers,
  Network,
} from 'lucide-react';
import { Bar, BarChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import type { PageKey } from '../components/Sidebar';
import type { DashboardStats } from '../types';

export function DashboardPage({
  stats,
  loading,
  onNavigate,
}: {
  stats: DashboardStats | null;
  loading: boolean;
  onNavigate: (p: PageKey) => void;
}) {
  const kpis = [
    {
      label: 'Repositories Indexed',
      value: stats ? `${stats.indexed_repositories} / ${stats.total_repositories}` : '—',
      icon: FolderGit2,
      sub: 'Isolated per session',
    },
    {
      label: 'Files Analyzed',
      value: stats ? stats.total_files.toLocaleString() : '—',
      icon: Code2,
      sub: stats ? `${stats.total_lines.toLocaleString()} lines of code` : 'AST-parsed',
    },
    {
      label: 'Functions & Classes',
      value: stats ? (stats.total_functions + stats.total_classes).toLocaleString() : '—',
      icon: Layers,
      sub: stats ? `${stats.total_functions} funcs · ${stats.total_classes} classes` : 'Tree-sitter + AST',
    },
    {
      label: 'Graph Nodes & Edges',
      value: stats ? stats.graph_nodes.toLocaleString() : '—',
      icon: Network,
      sub: stats ? `${stats.graph_edges.toLocaleString()} rels · ${stats.graph_backend === 'neo4j' ? 'Neo4j' : 'SQLite'}` : 'GraphRAG',
    },
  ];

  const langData = stats
    ? Object.entries(stats.languages)
        .slice(0, 8)
        .map(([name, count]) => ({ name, count }))
    : [];

  return (
    <div className="p-6 max-w-7xl mx-auto space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold tracking-tight text-[#f2f4f7]">Dashboard</h1>
          <p className="text-[13px] text-[#98a2b3] mt-1">
            Overview of indexed repositories, knowledge graph topology, and recent investigations.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            onClick={() => onNavigate('repositories')}
            className="px-3.5 py-1.5 rounded-md text-[13px] font-medium bg-indigo-600 hover:bg-indigo-500 text-white transition-colors cursor-pointer"
          >
            Add Repository
          </button>
          <button
            onClick={() => onNavigate('assistant')}
            className="px-3.5 py-1.5 rounded-md text-[13px] font-medium bg-[#161a22] hover:bg-[#1e2430] border border-[#2a3142] text-[#e6e9ef] transition-colors cursor-pointer"
          >
            Open Assistant
          </button>
        </div>
      </div>

      {/* Warning banner when LLM key isn't configured */}
      {stats && !stats.llm_configured && (
        <div className="rounded-lg border border-amber-500/25 bg-amber-500/5 px-4 py-3 flex items-center justify-between gap-4">
          <div className="flex items-center gap-2.5 text-[13px] text-amber-200/90">
            <AlertTriangle className="w-4 h-4 shrink-0 text-amber-400" />
            <span>
              <strong>LLM API key not configured.</strong> Hybrid retrieval, AST parsing, Knowledge Graph,
              Impact Analysis, and retrieval evaluation are active. Set <code className="font-mono text-amber-100">GEMINI_API_KEY</code> in <code className="font-mono text-amber-100">.env</code> to enable AI synthesis.
            </span>
          </div>
          <button
            onClick={() => onNavigate('settings')}
            className="text-[12px] font-medium text-amber-300 hover:text-amber-200 shrink-0 cursor-pointer"
          >
            Settings →
          </button>
        </div>
      )}

      {/* KPI Grid */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        {kpis.map(({ label, value, icon: Icon, sub }) => (
          <div
            key={label}
            className="rounded-lg border border-[#222733] bg-[#11141a] p-4 flex flex-col justify-between"
          >
            <div className="flex items-center justify-between">
              <span className="text-[12px] font-medium text-[#98a2b3]">{label}</span>
              <Icon className="w-4 h-4 text-[#667085]" />
            </div>
            <div className="mt-3 text-2xl font-semibold tracking-tight text-[#f2f4f7] font-mono">
              {loading && !stats ? '...' : value}
            </div>
            <div className="mt-1 text-[11px] text-[#667085]">{sub}</div>
          </div>
        ))}
      </div>

      {/* Main grid: Languages + Quick workflows */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <div className="lg:col-span-2 rounded-lg border border-[#222733] bg-[#11141a] p-5">
          <div className="flex items-center justify-between mb-4">
            <h2 className="text-[14px] font-semibold text-[#f2f4f7]">Language Distribution</h2>
            <span className="text-[11px] font-mono text-[#667085]">
              {stats ? `${stats.total_chunks.toLocaleString()} chunks` : ''}
            </span>
          </div>
          {langData.length > 0 ? (
            <div className="h-52">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={langData} margin={{ top: 4, right: 8, left: -20, bottom: 0 }}>
                  <XAxis dataKey="name" tick={{ fill: '#98a2b3', fontSize: 11 }} axisLine={false} tickLine={false} />
                  <YAxis tick={{ fill: '#667085', fontSize: 11 }} axisLine={false} tickLine={false} />
                  <Tooltip
                    contentStyle={{
                      background: '#161a22',
                      border: '1px solid #2b3242',
                      borderRadius: 6,
                      fontSize: 12,
                      color: '#e6e9ef',
                    }}
                  />
                  <Bar dataKey="count" fill="#6366f1" radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          ) : (
            <div className="h-52 flex flex-col items-center justify-center text-center border border-dashed border-[#262d3d] rounded-md">
              <FolderGit2 className="w-7 h-7 text-[#475467] mb-2" />
              <div className="text-[13px] text-[#98a2b3]">No repositories indexed yet</div>
              <button
                onClick={() => onNavigate('repositories')}
                className="mt-2 text-[12px] text-indigo-400 hover:text-indigo-300 cursor-pointer"
              >
                Upload a ZIP or connect a GitHub repo →
              </button>
            </div>
          )}
        </div>

        <div className="rounded-lg border border-[#222733] bg-[#11141a] p-5 flex flex-col justify-between">
          <div>
            <h2 className="text-[14px] font-semibold text-[#f2f4f7] mb-3">Investigation Workflows</h2>
            <div className="space-y-2">
              {[
                { key: 'assistant' as PageKey, title: 'AI Code Assistant', desc: 'Hybrid RAG + GraphRAG Q&A with citations', icon: Bot },
                { key: 'bug-investigation' as PageKey, title: 'Bug Investigation', desc: 'Parse stack traces & rank root-cause hypotheses', icon: AlertTriangle },
                { key: 'dependencies' as PageKey, title: 'Dependency Explorer', desc: 'Interactive React Flow knowledge graph', icon: GitFork },
                { key: 'impact' as PageKey, title: 'Impact Analysis', desc: 'Find callers & blast radius before modifying code', icon: Activity },
              ].map(({ key, title, desc, icon: Icon }) => (
                <button
                  key={key}
                  onClick={() => onNavigate(key)}
                  className="w-full text-left p-2.5 rounded-md border border-[#1f2531] bg-[#141821] hover:border-[#343e54] hover:bg-[#191e29] transition-colors flex items-center justify-between gap-2 cursor-pointer"
                >
                  <div className="flex items-center gap-2.5 min-w-0">
                    <Icon className="w-4 h-4 text-indigo-400 shrink-0" />
                    <div className="min-w-0">
                      <div className="text-[12.5px] font-medium text-[#e6e9ef]">{title}</div>
                      <div className="text-[11px] text-[#667085] truncate">{desc}</div>
                    </div>
                  </div>
                  <ArrowRight className="w-3.5 h-3.5 text-[#475467] shrink-0" />
                </button>
              ))}
            </div>
          </div>
        </div>
      </div>

      {/* Recent investigations & activity */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="rounded-lg border border-[#222733] bg-[#11141a] p-5">
          <h2 className="text-[14px] font-semibold text-[#f2f4f7] mb-3">Recent Investigations</h2>
          {stats && stats.recent_investigations.length > 0 ? (
            <div className="divide-y divide-[#1e2430]">
              {stats.recent_investigations.map((inv) => (
                <div key={inv.id} className="py-2.5">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-[10px] font-mono uppercase px-1.5 py-0.5 rounded bg-[#1b202d] text-indigo-300 border border-[#293246]">
                      {inv.kind}
                    </span>
                    <span className="text-[11px] text-[#667085] font-mono">
                      {new Date(inv.created_at).toLocaleString()}
                    </span>
                  </div>
                  <div className="text-[13px] font-medium text-[#e6e9ef] mt-1 truncate">{inv.query}</div>
                  {inv.summary && <div className="text-[12px] text-[#98a2b3] mt-0.5 line-clamp-2">{inv.summary}</div>}
                </div>
              ))}
            </div>
          ) : (
            <p className="text-[13px] text-[#667085]">No investigations recorded yet.</p>
          )}
        </div>

        <div className="rounded-lg border border-[#222733] bg-[#11141a] p-5">
          <h2 className="text-[14px] font-semibold text-[#f2f4f7] mb-3">Recent Activity</h2>
          {stats && stats.recent_activity.length > 0 ? (
            <div className="space-y-2.5">
              {stats.recent_activity.map((act) => (
                <div key={act.id} className="flex items-start justify-between gap-3 text-[12.5px]">
                  <div className="flex items-start gap-2 min-w-0">
                    <span className="w-1.5 h-1.5 rounded-full bg-indigo-400 mt-1.5 shrink-0" />
                    <span className="text-[#cfd6e3] truncate">{act.detail}</span>
                  </div>
                  <span className="text-[11px] font-mono text-[#667085] shrink-0">
                    {new Date(act.created_at).toLocaleTimeString()}
                  </span>
                </div>
              ))}
            </div>
          ) : (
            <p className="text-[13px] text-[#667085]">Activity will appear once you upload or connect a repository.</p>
          )}
        </div>
      </div>
    </div>
  );
}

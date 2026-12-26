import {
  Activity,
  AlertTriangle,
  BarChart3,
  Bot,
  FolderGit2,
  GitFork,
  LayoutDashboard,
  Settings,
  Terminal,
} from 'lucide-react';

export type PageKey =
  | 'dashboard'
  | 'repositories'
  | 'assistant'
  | 'bug-investigation'
  | 'dependencies'
  | 'impact'
  | 'evaluation'
  | 'settings';

interface SidebarProps {
  active: PageKey;
  onNavigate: (page: PageKey) => void;
  graphBackend?: string;
  llmConfigured?: boolean;
}

const NAV_ITEMS: Array<{ key: PageKey; label: string; icon: typeof LayoutDashboard }> = [
  { key: 'dashboard', label: 'Dashboard', icon: LayoutDashboard },
  { key: 'repositories', label: 'Repositories', icon: FolderGit2 },
  { key: 'assistant', label: 'AI Assistant', icon: Bot },
  { key: 'bug-investigation', label: 'Bug Investigation', icon: AlertTriangle },
  { key: 'dependencies', label: 'Dependency Explorer', icon: GitFork },
  { key: 'impact', label: 'Impact Analysis', icon: Activity },
  { key: 'evaluation', label: 'RAG Evaluation', icon: BarChart3 },
  { key: 'settings', label: 'Settings', icon: Settings },
];

export function Sidebar({ active, onNavigate, graphBackend, llmConfigured }: SidebarProps) {
  return (
    <aside className="w-60 shrink-0 border-r border-[#222733] bg-[#0e1117] flex flex-col">
      {/* Brand */}
      <div className="h-14 px-4 flex items-center gap-2.5 border-b border-[#222733]">
        <div className="w-7 h-7 rounded-md bg-indigo-500/15 border border-indigo-500/35 flex items-center justify-center text-indigo-400">
          <Terminal className="w-4 h-4" />
        </div>
        <div className="min-w-0">
          <div className="text-sm font-semibold tracking-tight text-[#f2f4f7] leading-tight">
            CodeTrace
          </div>
          <div className="text-[10px] font-mono text-[#667085] leading-tight">
            GraphRAG Investigator
          </div>
        </div>
      </div>

      {/* Navigation */}
      <nav className="flex-1 p-2.5 space-y-0.5 overflow-y-auto">
        {NAV_ITEMS.map(({ key, label, icon: Icon }) => {
          const isActive = active === key;
          return (
            <button
              key={key}
              onClick={() => onNavigate(key)}
              className={`w-full flex items-center gap-2.5 px-3 py-2 rounded-md text-[13px] font-medium transition-colors cursor-pointer ${
                isActive
                  ? 'bg-[#1a1f2b] text-[#f2f4f7] border border-[#2c3446]'
                  : 'text-[#98a2b3] hover:text-[#e6e9ef] hover:bg-[#151922] border border-transparent'
              }`}
            >
              <Icon className={`w-4 h-4 shrink-0 ${isActive ? 'text-indigo-400' : 'text-[#667085]'}`} />
              <span className="truncate">{label}</span>
            </button>
          );
        })}
      </nav>

      {/* Live system status footer */}
      <div className="p-3 border-t border-[#222733] space-y-2 text-[11px]">
        <div className="flex items-center justify-between text-[#98a2b3]">
          <span>Graph Store</span>
          <span className="font-mono flex items-center gap-1.5 text-[#cfd6e3]">
            <span
              className={`w-1.5 h-1.5 rounded-full ${
                graphBackend === 'neo4j' ? 'bg-emerald-400' : 'bg-amber-400'
              }`}
            />
            {graphBackend === 'neo4j' ? 'Neo4j' : 'SQLite'}
          </span>
        </div>
        <div className="flex items-center justify-between text-[#98a2b3]">
          <span>LLM Engine</span>
          <span className="font-mono flex items-center gap-1.5 text-[#cfd6e3]">
            <span
              className={`w-1.5 h-1.5 rounded-full ${
                llmConfigured ? 'bg-emerald-400' : 'bg-zinc-500'
              }`}
            />
            {llmConfigured ? 'Ready' : 'No API Key'}
          </span>
        </div>
      </div>
    </aside>
  );
}

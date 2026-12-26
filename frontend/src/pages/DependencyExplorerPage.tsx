import { useEffect, useState } from 'react';
import { Activity, Filter, Loader2, Search, X } from 'lucide-react';
import { RepoSelector } from '../components/Common';
import { GraphCanvas } from '../components/GraphCanvas';
import { api } from '../services/api';
import type { GraphNodeData, GraphResponse, Repository } from '../types';

const ALL_RELS = ['CALLS', 'IMPORTS', 'DEPENDS_ON', 'INHERITS', 'CONTAINS'];
const ALL_TYPES = ['File', 'Class', 'Function', 'Method', 'Module', 'Import'];

export function DependencyExplorerPage({
  repos,
  selectedRepoId,
  onSelectRepo,
  onJumpToImpact,
}: {
  repos: Repository[];
  selectedRepoId: string;
  onSelectRepo: (id: string) => void;
  onJumpToImpact: (symbolName: string) => void;
}) {
  const indexed = repos.filter((r) => r.status === 'completed');
  const activeRepoId = indexed.some((r) => r.id === selectedRepoId)
    ? selectedRepoId
    : indexed[0]?.id || '';

  const [graph, setGraph] = useState<GraphResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [search, setSearch] = useState('');
  const [selectedRels, setSelectedRels] = useState<string[]>(['CALLS', 'IMPORTS', 'DEPENDS_ON', 'INHERITS']);
  const [selectedTypes, setSelectedTypes] = useState<string[]>(['File', 'Class', 'Function', 'Method']);
  const [selectedNode, setSelectedNode] = useState<GraphNodeData | null>(null);
  const [focused, setFocused] = useState(false);
  const [err, setErr] = useState('');

  const loadGraph = async () => {
    if (!activeRepoId) return;
    setLoading(true);
    setFocused(false);
    setErr('');
    try {
      const res = await api.getGraph(activeRepoId, {
        rel_types: selectedRels,
        node_types: selectedTypes,
        search: search.trim() || undefined,
        limit: 120,
      });
      setGraph(res);
    } catch (e: any) {
      setErr(e.message || 'Failed loading graph');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (activeRepoId) {
      loadGraph();
    } else {
      setGraph(null);
    }
  }, [activeRepoId, selectedRels.join(','), selectedTypes.join(',')]);

  const toggleItem = (list: string[], item: string, setter: (v: string[]) => void) => {
    setter(list.includes(item) ? list.filter((x) => x !== item) : [...list, item]);
  };

  const expandNeighbors = async (node: GraphNodeData) => {
    if (!activeRepoId) return;
    setLoading(true);
    try {
      const res = await api.getNeighbors(activeRepoId, node.id, 2);
      setGraph(res);
      setFocused(true);
    } catch (e: any) {
      setErr(e.message);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="p-6 max-w-7xl mx-auto space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold tracking-tight text-[#f2f4f7]">Dependency Explorer</h1>
          <p className="text-[13px] text-[#98a2b3] mt-1">
            Interactive GraphRAG knowledge graph showing files, classes, functions, calls, imports, and inheritance.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <RepoSelector repos={repos} value={activeRepoId} onChange={onSelectRepo} />
          {graph && (
            <span className="text-[11px] font-mono px-2.5 py-1.5 rounded-md border border-[#252c3b] bg-[#141821] text-[#cfd6e3]">
              {graph.backend === 'neo4j' ? 'Neo4j' : 'SQLite fallback'} · {graph.nodes.length}/{graph.total_nodes} nodes · {graph.edges.length} edges
            </span>
          )}
        </div>
      </div>

      {/* Filters bar */}
      <div className="rounded-lg border border-[#222733] bg-[#11141a] p-3.5 space-y-3">
        <div className="flex flex-wrap items-center gap-2">
          <div className="relative flex-1 min-w-[200px]">
            <Search className="w-3.5 h-3.5 text-[#667085] absolute left-2.5 top-2.5" />
            <input
              type="text"
              placeholder="Search functions, classes, or file names..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              onKeyDown={(e) => e.key === 'Enter' && loadGraph()}
              className="w-full bg-[#141821] border border-[#283040] rounded-md pl-8 pr-3 py-1.5 text-[12.5px] text-[#e6e9ef] outline-none focus:border-indigo-500"
            />
          </div>
          <button
            onClick={loadGraph}
            className="px-3 py-1.5 rounded-md bg-indigo-600 hover:bg-indigo-500 text-white text-[12.5px] font-medium cursor-pointer"
          >
            Apply
          </button>
          {focused && (
            <button
              onClick={loadGraph}
              className="px-3 py-1.5 rounded-md bg-[#1c222e] border border-[#2d3648] text-[12.5px] text-[#e6e9ef] cursor-pointer"
            >
              Reset View
            </button>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-x-6 gap-y-2 text-[11.5px]">
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="text-[#667085] flex items-center gap-1 mr-1"><Filter className="w-3 h-3" /> Edges:</span>
            {ALL_RELS.map((rel) => (
              <button
                key={rel}
                onClick={() => toggleItem(selectedRels, rel, setSelectedRels)}
                className={`px-2 py-0.5 rounded font-mono cursor-pointer border transition-colors ${
                  selectedRels.includes(rel)
                    ? 'bg-indigo-500/20 border-indigo-500/40 text-indigo-200'
                    : 'bg-[#141821] border-[#252c3b] text-[#667085]'
                }`}
              >
                {rel}
              </button>
            ))}
          </div>
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="text-[#667085] mr-1">Nodes:</span>
            {ALL_TYPES.map((nt) => (
              <button
                key={nt}
                onClick={() => toggleItem(selectedTypes, nt, setSelectedTypes)}
                className={`px-2 py-0.5 rounded font-mono cursor-pointer border transition-colors ${
                  selectedTypes.includes(nt)
                    ? 'bg-emerald-500/15 border-emerald-500/35 text-emerald-200'
                    : 'bg-[#141821] border-[#252c3b] text-[#667085]'
                }`}
              >
                {nt}
              </button>
            ))}
          </div>
        </div>
      </div>

      {err && <div className="p-3 rounded border border-rose-500/30 bg-rose-500/10 text-[13px] text-rose-200">{err}</div>}

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        <div className={selectedNode ? 'lg:col-span-9' : 'lg:col-span-12'}>
          {loading ? (
            <div className="h-[560px] rounded-lg border border-[#222733] bg-[#0b0d11] flex items-center justify-center text-[#98a2b3] text-[13px] gap-2">
              <Loader2 className="w-4 h-4 animate-spin text-indigo-400" /> Loading knowledge graph...
            </div>
          ) : graph && graph.nodes.length > 0 ? (
            <GraphCanvas
              nodes={graph.nodes}
              edges={graph.edges}
              highlightId={selectedNode?.id}
              onNodeSelect={setSelectedNode}
              height={560}
            />
          ) : (
            <div className="h-[460px] rounded-lg border border-dashed border-[#262e3e] bg-[#0e1117] flex items-center justify-center text-[13px] text-[#667085]">
              {activeRepoId ? 'No graph nodes match the selected filters.' : 'Select an indexed repository to visualize dependencies.'}
            </div>
          )}
        </div>

        {selectedNode && (
          <div className="lg:col-span-3 rounded-lg border border-[#222733] bg-[#11141a] p-4 space-y-3 h-fit">
            <div className="flex items-start justify-between gap-2">
              <div>
                <span className="text-[10px] font-mono uppercase px-1.5 py-0.5 rounded bg-indigo-500/15 text-indigo-300 border border-indigo-500/30">
                  {selectedNode.node_type}
                </span>
                <h3 className="text-[14px] font-semibold text-[#f2f4f7] mt-1.5 break-all">
                  {selectedNode.name}
                </h3>
              </div>
              <button onClick={() => setSelectedNode(null)} className="text-[#667085] hover:text-[#e6e9ef] cursor-pointer">
                <X className="w-4 h-4" />
              </button>
            </div>
            <div className="space-y-1.5 text-[12px] text-[#98a2b3]">
              {selectedNode.file_path && (
                <div>
                  <div className="text-[10.5px] uppercase text-[#667085]">File</div>
                  <div className="font-mono text-[#cfd6e3] break-all">{selectedNode.file_path}</div>
                </div>
              )}
              {selectedNode.start_line > 0 && (
                <div>
                  <div className="text-[10.5px] uppercase text-[#667085]">Lines</div>
                  <div className="font-mono text-[#cfd6e3]">{selectedNode.start_line}–{selectedNode.end_line}</div>
                </div>
              )}
              {selectedNode.properties?.signature && (
                <div>
                  <div className="text-[10.5px] uppercase text-[#667085]">Signature</div>
                  <pre className="mt-0.5 p-2 rounded bg-[#0e1117] font-mono text-[10.5px] text-indigo-200 overflow-x-auto">
                    {selectedNode.properties.signature}
                  </pre>
                </div>
              )}
            </div>
            <div className="pt-2 space-y-2">
              <button
                onClick={() => expandNeighbors(selectedNode)}
                className="w-full py-1.5 rounded-md bg-[#1a2130] hover:bg-[#232c40] border border-[#2d374e] text-[12.5px] text-[#e6e9ef] cursor-pointer"
              >
                Focus 2-Hop Neighbors
              </button>
              <button
                onClick={() => onJumpToImpact(selectedNode.name)}
                className="w-full py-1.5 rounded-md bg-indigo-600 hover:bg-indigo-500 text-[12.5px] font-medium text-white inline-flex items-center justify-center gap-1.5 cursor-pointer"
              >
                <Activity className="w-3.5 h-3.5" /> Analyze Impact
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

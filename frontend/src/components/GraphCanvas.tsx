import { useMemo } from 'react';
import {
  Background,
  BackgroundVariant,
  Controls,
  MarkerType,
  MiniMap,
  ReactFlow,
  type Edge,
  type Node,
} from '@xyflow/react';
import '@xyflow/react/dist/style.css';
import type { GraphEdgeData, GraphNodeData } from '../types';

const NODE_COLORS: Record<string, { bg: string; border: string; text: string }> = {
  File: { bg: '#161c28', border: '#3b82f6', text: '#bfdbfe' },
  Module: { bg: '#181924', border: '#64748b', text: '#cbd5e1' },
  Class: { bg: '#1f1829', border: '#a855f7', text: '#e9d5ff' },
  Function: { bg: '#12211d', border: '#10b981', text: '#a7f3d0' },
  Method: { bg: '#112224', border: '#06b6d4', text: '#a5f3fc' },
  Import: { bg: '#211c14', border: '#d97706', text: '#fde68a' },
};

const EDGE_COLORS: Record<string, string> = {
  CALLS: '#10b981',
  IMPORTS: '#f59e0b',
  CONTAINS: '#475569',
  INHERITS: '#a855f7',
  DEPENDS_ON: '#6366f1',
};

function computeLayout(nodes: GraphNodeData[], highlightId?: string): Node[] {
  // Group nodes cleanly by type column for crisp, readable architecture layout
  const groups: Record<string, GraphNodeData[]> = {
    Module: [],
    File: [],
    Class: [],
    Function: [],
    Method: [],
    Import: [],
  };
  for (const n of nodes) {
    (groups[n.node_type] ||= []).push(n);
  }

  const order = ['Module', 'File', 'Class', 'Function', 'Method', 'Import'];
  const flowNodes: Node[] = [];
  let colX = 0;

  for (const type of order) {
    const items = groups[type] || [];
    if (items.length === 0) continue;

    // Wrap tall columns into sub-columns so the graph stays compact and legible
    const perCol = Math.max(8, Math.ceil(Math.sqrt(items.length * 2.2)));
    const palette = NODE_COLORS[type] || NODE_COLORS.File;

    items.forEach((item, idx) => {
      const subCol = Math.floor(idx / perCol);
      const row = idx % perCol;
      const isHighlight = highlightId && item.id === highlightId;
      flowNodes.push({
        id: item.id,
        position: { x: colX + subCol * 240, y: row * 78 },
        data: {
          label: (
            <div className="text-left leading-tight">
              <div className="flex items-center gap-1.5 mb-0.5">
                <span
                  className="text-[9px] uppercase tracking-wider font-mono px-1 rounded"
                  style={{ background: `${palette.border}25`, color: palette.text }}
                >
                  {item.node_type}
                </span>
              </div>
              <div className="text-[12px] font-medium truncate max-w-[170px] text-[#e6e9ef]">
                {item.name}
              </div>
              {item.file_path && item.node_type !== 'File' && (
                <div className="text-[10px] font-mono truncate max-w-[170px] text-[#7c879b]">
                  {item.file_path.split('/').slice(-2).join('/')}
                </div>
              )}
            </div>
          ),
        },
        style: {
          background: isHighlight ? '#231f42' : palette.bg,
          border: isHighlight ? '2px solid #818cf8' : `1px solid ${palette.border}99`,
          borderRadius: 8,
          padding: '7px 10px',
          width: 196,
          boxShadow: isHighlight ? '0 0 0 3px rgba(129,140,248,0.2)' : '0 2px 6px rgba(0,0,0,0.25)',
        },
      });
    });

    const numSubCols = Math.ceil(items.length / perCol);
    colX += numSubCols * 240 + 70;
  }

  return flowNodes;
}

export function GraphCanvas({
  nodes,
  edges,
  highlightId,
  onNodeSelect,
  height = 560,
}: {
  nodes: GraphNodeData[];
  edges: GraphEdgeData[];
  highlightId?: string;
  onNodeSelect?: (node: GraphNodeData) => void;
  height?: number | string;
}) {
  const flowNodes = useMemo(() => computeLayout(nodes, highlightId), [nodes, highlightId]);
  const nodeMap = useMemo(() => new Map(nodes.map((n) => [n.id, n])), [nodes]);

  const flowEdges: Edge[] = useMemo(
    () =>
      edges.map((e) => {
        const color = EDGE_COLORS[e.rel_type] || '#64748b';
        return {
          id: e.id,
          source: e.source,
          target: e.target,
          label: e.rel_type,
          animated: e.rel_type === 'CALLS',
          style: { stroke: color, strokeWidth: e.rel_type === 'CONTAINS' ? 1 : 1.5, opacity: 0.8 },
          labelStyle: { fill: '#98a2b3', fontSize: 9, fontFamily: 'JetBrains Mono, monospace' },
          labelBgStyle: { fill: '#0b0d11', fillOpacity: 0.85 },
          markerEnd: { type: MarkerType.ArrowClosed, color, width: 14, height: 14 },
        };
      }),
    [edges]
  );

  return (
    <div style={{ height }} className="w-full rounded-lg overflow-hidden border border-[#222733] bg-[#0b0d11]">
      <ReactFlow
        nodes={flowNodes}
        edges={flowEdges}
        fitView
        fitViewOptions={{ padding: 0.15 }}
        minZoom={0.15}
        maxZoom={2}
        onNodeClick={(_, n) => {
          const found = nodeMap.get(n.id);
          if (found && onNodeSelect) onNodeSelect(found);
        }}
      >
        <Background variant={BackgroundVariant.Dots} gap={20} size={1} color="#1f2533" />
        <Controls />
        <MiniMap
          style={{ background: '#11141a', border: '1px solid #222733' }}
          nodeColor={(n) => {
            const orig = nodeMap.get(n.id);
            return (orig && NODE_COLORS[orig.node_type]?.border) || '#475569';
          }}
        />
      </ReactFlow>
    </div>
  );
}

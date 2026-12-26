import { useEffect, useRef, useState } from 'react';
import {
  ChevronDown,
  ChevronRight,
  Code2,
  Loader2,
  MessageSquarePlus,
  Network,
  Send,
  ShieldAlert,
  Trash2,
} from 'lucide-react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import { RepoSelector } from '../components/Common';
import { api } from '../services/api';
import type { ChatMessage, ConversationItem, Repository } from '../types';

const EXAMPLE_QUESTIONS = [
  'Summarize the architecture of this project.',
  'Where is authentication or login implemented?',
  'Which files might be affected if I change the core service?',
  'Explain the main API execution flow.',
];

export function AssistantPage({
  repos,
  selectedRepoId,
  onSelectRepo,
}: {
  repos: Repository[];
  selectedRepoId: string;
  onSelectRepo: (id: string) => void;
}) {
  const indexedRepos = repos.filter((r) => r.status === 'completed');
  const activeRepoId = indexedRepos.some((r) => r.id === selectedRepoId)
    ? selectedRepoId
    : indexedRepos[0]?.id || '';

  const [conversations, setConversations] = useState<ConversationItem[]>([]);
  const [activeConvId, setActiveConvId] = useState<string>('');
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [question, setQuestion] = useState('');
  const [loading, setLoading] = useState(false);
  const [useReranking, setUseReranking] = useState(true);
  const [useGraph, setUseGraph] = useState(true);
  const [expandedMsg, setExpandedMsg] = useState<Record<string, boolean>>({});
  const [error, setError] = useState('');
  const endRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!activeRepoId) {
      setConversations([]);
      return;
    }
    api.listConversations(activeRepoId).then(setConversations).catch(() => {});
  }, [activeRepoId]);

  useEffect(() => {
    if (!activeConvId) {
      setMessages([]);
      return;
    }
    api.getMessages(activeConvId).then(setMessages).catch(() => {});
  }, [activeConvId]);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages, loading]);

  const ask = async (text?: string) => {
    const q = (text ?? question).trim();
    if (!q || !activeRepoId || loading) return;
    setError('');
    setQuestion('');
    const optimisticUser: ChatMessage = {
      id: `tmp-${Date.now()}`,
      role: 'user',
      content: q,
      created_at: new Date().toISOString(),
    };
    setMessages((prev) => [...prev, optimisticUser]);
    setLoading(true);

    try {
      const res = await api.queryAssistant({
        repo_id: activeRepoId,
        question: q,
        conversation_id: activeConvId || undefined,
        top_k: 8,
        use_reranking: useReranking,
        use_graph: useGraph,
      });
      setActiveConvId(res.conversation_id);
      setMessages((prev) => [
        ...prev,
        {
          id: res.message_id,
          role: 'assistant',
          content: res.raw_markdown,
          structured: {
            answer: res.answer,
            retrieved_chunks: res.retrieved_chunks,
          },
          created_at: new Date().toISOString(),
        },
      ]);
      setExpandedMsg((p) => ({ ...p, [res.message_id]: true }));
      api.listConversations(activeRepoId).then(setConversations).catch(() => {});
    } catch (err: any) {
      setError(err.message || 'Query failed');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="h-[calc(100vh-0px)] flex overflow-hidden">
      {/* Conversation history sidebar */}
      <div className="w-64 shrink-0 border-r border-[#222733] bg-[#0e1117] flex flex-col">
        <div className="p-3 border-b border-[#222733] space-y-2">
          <RepoSelector repos={repos} value={activeRepoId} onChange={(id) => { onSelectRepo(id); setActiveConvId(''); }} />
          <button
            onClick={() => {
              setActiveConvId('');
              setMessages([]);
            }}
            className="w-full inline-flex items-center justify-center gap-1.5 px-3 py-1.5 rounded-md bg-[#171c26] hover:bg-[#1f2634] border border-[#283145] text-[12.5px] font-medium text-[#e6e9ef] cursor-pointer"
          >
            <MessageSquarePlus className="w-3.5 h-3.5" /> New Investigation
          </button>
        </div>
        <div className="flex-1 overflow-y-auto p-2 space-y-0.5">
          {conversations.length === 0 ? (
            <div className="p-3 text-[12px] text-[#667085]">No conversations yet.</div>
          ) : (
            conversations.map((c) => (
              <div
                key={c.id}
                onClick={() => setActiveConvId(c.id)}
                className={`group flex items-center justify-between gap-1 px-2.5 py-2 rounded-md text-[12.5px] cursor-pointer ${
                  activeConvId === c.id ? 'bg-[#1a202d] text-[#f2f4f7]' : 'text-[#98a2b3] hover:bg-[#141821]'
                }`}
              >
                <span className="truncate">{c.title}</span>
                <button
                  onClick={async (e) => {
                    e.stopPropagation();
                    await api.deleteConversation(c.id);
                    if (activeConvId === c.id) setActiveConvId('');
                    setConversations((prev) => prev.filter((x) => x.id !== c.id));
                  }}
                  className="opacity-0 group-hover:opacity-100 p-0.5 text-[#667085] hover:text-rose-300 cursor-pointer"
                >
                  <Trash2 className="w-3.5 h-3.5" />
                </button>
              </div>
            ))
          )}
        </div>
        <div className="p-3 border-t border-[#222733] space-y-2 text-[12px] text-[#98a2b3]">
          <label className="flex items-center justify-between cursor-pointer">
            <span>Enable Reranking</span>
            <input
              type="checkbox"
              checked={useReranking}
              onChange={(e) => setUseReranking(e.target.checked)}
              className="accent-indigo-500"
            />
          </label>
          <label className="flex items-center justify-between cursor-pointer">
            <span>GraphRAG Expansion</span>
            <input
              type="checkbox"
              checked={useGraph}
              onChange={(e) => setUseGraph(e.target.checked)}
              className="accent-indigo-500"
            />
          </label>
        </div>
      </div>

      {/* Main chat area */}
      <div className="flex-1 flex flex-col min-w-0 bg-[#0b0d11]">
        <div className="h-14 px-5 border-b border-[#222733] flex items-center justify-between shrink-0">
          <div>
            <div className="text-[14px] font-semibold text-[#f2f4f7]">AI Code Investigation Assistant</div>
            <div className="text-[11px] text-[#667085]">Grounded answers backed by Qdrant + BM25 + Knowledge Graph evidence</div>
          </div>
        </div>

        <div className="flex-1 overflow-y-auto px-5 py-6 space-y-5">
          {!activeRepoId && (
            <div className="max-w-xl mx-auto mt-16 p-6 rounded-lg border border-dashed border-[#2a3142] text-center text-[13px] text-[#98a2b3]">
              Upload or connect and index a repository first on the <strong>Repositories</strong> page.
            </div>
          )}

          {activeRepoId && messages.length === 0 && (
            <div className="max-w-2xl mx-auto mt-10 space-y-4">
              <div className="text-center">
                <h2 className="text-lg font-semibold text-[#f2f4f7]">Investigate your codebase</h2>
                <p className="text-[13px] text-[#98a2b3] mt-1">
                  Every answer uses retrieved source code and knowledge graph relationships.
                </p>
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                {EXAMPLE_QUESTIONS.map((eq) => (
                  <button
                    key={eq}
                    onClick={() => ask(eq)}
                    className="text-left p-3 rounded-lg border border-[#222733] bg-[#11141a] hover:border-indigo-500/40 hover:bg-[#151923] text-[12.5px] text-[#cfd6e3] transition-colors cursor-pointer"
                  >
                    {eq}
                  </button>
                ))}
              </div>
            </div>
          )}

          {messages.map((m) => {
            const ans = m.structured?.answer;
            const chunks = m.structured?.retrieved_chunks || [];
            const isOpen = !!expandedMsg[m.id];

            if (m.role === 'user') {
              return (
                <div key={m.id} className="max-w-3xl mx-auto flex justify-end">
                  <div className="px-4 py-2.5 rounded-lg bg-indigo-600/20 border border-indigo-500/30 text-[13.5px] text-[#eef2ff] max-w-[85%]">
                    {m.content}
                  </div>
                </div>
              );
            }

            return (
              <div key={m.id} className="max-w-3xl mx-auto space-y-2.5">
                <div className="rounded-lg border border-[#222733] bg-[#11141a] p-4">
                  {ans && (
                    <div className="flex flex-wrap items-center gap-2 mb-3 pb-2.5 border-b border-[#1d2330] text-[10.5px] font-mono">
                      <span className="px-1.5 py-0.5 rounded bg-indigo-500/15 text-indigo-300 border border-indigo-500/25">
                        route: {ans.routing_strategy}
                      </span>
                      <span className="px-1.5 py-0.5 rounded bg-[#1a202d] text-[#98a2b3] border border-[#293246]">
                        evidence: {ans.evidence_level}
                      </span>
                      {ans.model_used && (
                        <span className="px-1.5 py-0.5 rounded bg-[#1a202d] text-[#98a2b3] border border-[#293246]">
                          model: {ans.model_used}
                        </span>
                      )}
                      {ans.prompt_injection_warnings > 0 && (
                        <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-amber-500/15 text-amber-300 border border-amber-500/30">
                          <ShieldAlert className="w-3 h-3" /> {ans.prompt_injection_warnings} untrusted tag neutralized
                        </span>
                      )}
                    </div>
                  )}
                  <div className="ct-markdown">
                    <ReactMarkdown remarkPlugins={[remarkGfm]}>{m.content}</ReactMarkdown>
                  </div>

                  {/* Expandable Evidence Panel */}
                  {(chunks.length > 0 || (ans?.graph_paths?.length || 0) > 0) && (
                    <div className="mt-4 pt-3 border-t border-[#1e2430]">
                      <button
                        onClick={() => setExpandedMsg((p) => ({ ...p, [m.id]: !isOpen }))}
                        className="inline-flex items-center gap-1.5 text-[12px] font-medium text-indigo-300 hover:text-indigo-200 cursor-pointer"
                      >
                        {isOpen ? <ChevronDown className="w-4 h-4" /> : <ChevronRight className="w-4 h-4" />}
                        <Code2 className="w-3.5 h-3.5" />
                        Retrieved Evidence ({chunks.length} snippets · {ans?.graph_paths?.length || 0} graph paths)
                      </button>

                      {isOpen && (
                        <div className="mt-3 space-y-2.5">
                          {ans?.graph_paths && ans.graph_paths.length > 0 && (
                            <div className="p-2.5 rounded border border-[#222938] bg-[#0e1117]">
                              <div className="flex items-center gap-1.5 text-[11px] font-semibold text-[#98a2b3] mb-1.5">
                                <Network className="w-3.5 h-3.5 text-emerald-400" /> Knowledge Graph Paths
                              </div>
                              <div className="space-y-1 font-mono text-[11px] text-[#cfd6e3]">
                                {ans.graph_paths.slice(0, 12).map((gp, i) => (
                                  <div key={i} className="truncate">{gp}</div>
                                ))}
                              </div>
                            </div>
                          )}

                          {chunks.map((c) => (
                            <div key={c.chunk_id} className="rounded border border-[#222938] bg-[#0e1117] overflow-hidden">
                              <div className="px-2.5 py-1.5 border-b border-[#1d2330] flex flex-wrap items-center justify-between gap-2 text-[11px] font-mono">
                                <span className="text-indigo-300">
                                  {c.file_path}:{c.start_line}-{c.end_line}
                                  {c.symbol_name ? ` · ${c.symbol_name}` : ''}
                                </span>
                                <span className="text-[#667085]">
                                  {c.source} · score {c.final_score.toFixed(3)}
                                </span>
                              </div>
                              <pre className="p-2.5 text-[11px] font-mono text-[#cfd6e3] overflow-x-auto max-h-44">
                                {c.content}
                              </pre>
                            </div>
                          ))}
                        </div>
                      )}
                    </div>
                  )}
                </div>
              </div>
            );
          })}

          {loading && (
            <div className="max-w-3xl mx-auto flex items-center gap-2 text-[13px] text-[#98a2b3]">
              <Loader2 className="w-4 h-4 animate-spin text-indigo-400" />
              Retrieving code via hybrid search & traversing knowledge graph...
            </div>
          )}
          {error && (
            <div className="max-w-3xl mx-auto p-3 rounded border border-rose-500/30 bg-rose-500/10 text-[13px] text-rose-200">
              {error}
            </div>
          )}
          <div ref={endRef} />
        </div>

        {/* Input box */}
        <form
          onSubmit={(e) => {
            e.preventDefault();
            ask();
          }}
          className="p-4 border-t border-[#222733] bg-[#0e1117]"
        >
          <div className="max-w-3xl mx-auto flex items-end gap-2">
            <textarea
              rows={2}
              disabled={!activeRepoId || loading}
              placeholder={
                activeRepoId
                  ? 'Ask about architecture, dependencies, login flow, or bugs...'
                  : 'Index a repository first to start asking questions'
              }
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && !e.shiftKey) {
                  e.preventDefault();
                  ask();
                }
              }}
              className="flex-1 resize-none rounded-md bg-[#141821] border border-[#283040] px-3 py-2 text-[13px] text-[#e6e9ef] outline-none focus:border-indigo-500"
            />
            <button
              type="submit"
              disabled={!activeRepoId || !question.trim() || loading}
              className="h-[60px] px-4 rounded-md bg-indigo-600 hover:bg-indigo-500 disabled:opacity-40 text-white inline-flex items-center gap-1.5 text-[13px] font-medium cursor-pointer"
            >
              <Send className="w-4 h-4" /> Ask
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}

import { CheckCircle2, Clock, Loader2, XCircle } from 'lucide-react';
import type { Repository } from '../types';

export function StatusBadge({ status }: { status: Repository['status'] }) {
  if (status === 'completed') {
    return (
      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[11px] font-medium bg-emerald-500/10 text-emerald-300 border border-emerald-500/25">
        <CheckCircle2 className="w-3 h-3" /> Indexed
      </span>
    );
  }
  if (status === 'indexing') {
    return (
      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[11px] font-medium bg-indigo-500/15 text-indigo-300 border border-indigo-500/30">
        <Loader2 className="w-3 h-3 animate-spin" /> Indexing
      </span>
    );
  }
  if (status === 'failed') {
    return (
      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[11px] font-medium bg-rose-500/10 text-rose-300 border border-rose-500/25">
        <XCircle className="w-3 h-3" /> Failed
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[11px] font-medium bg-zinc-500/10 text-zinc-300 border border-zinc-500/25">
      <Clock className="w-3 h-3" /> Queued
    </span>
  );
}

export function RepoSelector({
  repos,
  value,
  onChange,
  onlyIndexed = true,
}: {
  repos: Repository[];
  value: string;
  onChange: (id: string) => void;
  onlyIndexed?: boolean;
}) {
  const list = onlyIndexed ? repos.filter((r) => r.status === 'completed') : repos;
  return (
    <select
      value={value}
      onChange={(e) => onChange(e.target.value)}
      className="bg-[#141821] border border-[#283040] text-[#e6e9ef] text-[13px] rounded-md px-3 py-1.5 outline-none focus:border-indigo-500 transition-colors min-w-[210px]"
    >
      {list.length === 0 ? (
        <option value="">No indexed repositories</option>
      ) : (
        list.map((r) => (
          <option key={r.id} value={r.id}>
            {r.name} ({r.total_files} files)
          </option>
        ))
      )}
    </select>
  );
}

import { MessageSquare, Trash2 } from "lucide-react";
import type { ConversationSummary } from "../api/client";

interface Props {
  conversations: ConversationSummary[] | undefined;
  activeId: string | null;
  onSelect: (id: string) => void;
  onDelete: (id: string) => void;
}

export function ConversationsSidebar({ conversations, activeId, onSelect, onDelete }: Props) {
  return (
    <div className="space-y-2">
      <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
        Conversations
      </h3>
      <div className="space-y-0.5">
        {!conversations || conversations.length === 0 ? (
          <p className="text-xs text-slate-300 italic">no conversations yet</p>
        ) : (
          conversations.map((c) => (
            <div
              key={c.id}
              className={`group flex items-center gap-2 rounded px-2 py-1.5 text-xs cursor-pointer ${
                activeId === c.id ? "bg-brand-100 text-brand-700" : "hover:bg-slate-100 text-slate-600"
              }`}
              onClick={() => onSelect(c.id)}
            >
              <MessageSquare className="h-3.5 w-3.5 shrink-0" />
              <span className="flex-1 truncate">{c.title}</span>
              <button
                onClick={(e) => {
                  e.stopPropagation();
                  onDelete(c.id);
                }}
                className="text-slate-300 opacity-0 transition hover:text-red-500 group-hover:opacity-100"
              >
                <Trash2 className="h-3 w-3" />
              </button>
            </div>
          ))
        )}
      </div>
    </div>
  );
}

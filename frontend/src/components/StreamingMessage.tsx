import { useState } from "react";
import { ChevronDown, ChevronRight, FileText, Wrench } from "lucide-react";
import ReactMarkdown from "react-markdown";
import type { ChatMessage } from "../store/chat";
import { CitationBadge } from "./CitationBadge";

interface Props {
  message: ChatMessage;
}

export function StreamingMessage({ message }: Props) {
  const [evidenceOpen, setEvidenceOpen] = useState(true);

  const isUser = message.role === "user";

  return (
    <div className={`flex ${isUser ? "justify-end" : "justify-start"} px-4 py-2`}>
      <div
        className={`max-w-[85%] rounded-2xl px-4 py-2.5 ${
          isUser
            ? "bg-brand-600 text-white"
            : "bg-white border border-slate-200 shadow-sm"
        }`}
      >
        {isUser ? (
          <p className="text-sm whitespace-pre-wrap">{message.content}</p>
        ) : (
          <div className="space-y-2">
            <div className="prose prose-sm max-w-none prose-p:my-1 prose-ul:my-1">
              <ReactMarkdown>{message.content || "..."}</ReactMarkdown>
              {message.streaming && (
                <span className="inline-block h-4 w-2 animate-pulse bg-brand-500 align-middle" />
              )}
            </div>

            {message.toolCalls.length > 0 && (
              <div className="flex flex-wrap gap-1 text-xs text-slate-500">
                {message.toolCalls.map((tc, i) => (
                  <span key={i} className="inline-flex items-center gap-1 rounded bg-slate-100 px-1.5 py-0.5">
                    <Wrench className="h-3 w-3" /> {tc}
                  </span>
                ))}
              </div>
            )}

            {message.sources.length > 0 && (
              <div className="border-t border-slate-100 pt-2">
                <button
                  onClick={() => setEvidenceOpen((o) => !o)}
                  className="flex items-center gap-1 text-xs font-semibold text-slate-600 hover:text-slate-800"
                >
                  {evidenceOpen ? <ChevronDown className="h-3 w-3" /> : <ChevronRight className="h-3 w-3" />}
                  Evidence ({message.sources.length})
                </button>
                {evidenceOpen && (
                  <div className="mt-1.5 space-y-1.5">
                    {message.sources.map((src, i) => (
                      <div
                        key={i}
                        className="rounded-lg border border-slate-200 bg-slate-50 p-2 text-xs"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="flex items-center gap-1 font-medium text-slate-700">
                            <FileText className="h-3 w-3" /> {src.file_name}
                            {src.section && <span className="text-slate-400">| {src.section}</span>}
                            {src.page_number > 0 && <span className="text-slate-400">| p.{src.page_number}</span>}
                          </span>
                          <CitationBadge citation={src} />
                        </div>
                        <p className="mt-1 text-slate-500 line-clamp-3">{src.excerpt}</p>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}

            {!message.verified && message.sources.length > 0 && (
              <div className="rounded bg-amber-50 px-2 py-1 text-xs text-amber-700">
                Some citations could not be verified against retrieved documents.
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}

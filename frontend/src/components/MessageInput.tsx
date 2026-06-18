import { useState, useRef, type KeyboardEvent } from "react";
import { Send, Loader2 } from "lucide-react";

interface Props {
  onSend: (text: string) => void;
  disabled: boolean;
  provider?: string;
  model?: string;
}

export function MessageInput({ onSend, disabled, provider, model }: Props) {
  const [text, setText] = useState("");
  const ref = useRef<HTMLTextAreaElement>(null);

  const send = () => {
    const trimmed = text.trim();
    if (!trimmed || disabled) return;
    onSend(trimmed);
    setText("");
    if (ref.current) ref.current.style.height = "auto";
  };

  const onKey = (e: KeyboardEvent) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      send();
    }
  };

  return (
    <div className="border-t border-slate-200 bg-white p-3">
      <div className="flex items-end gap-2">
        <textarea
          ref={ref}
          value={text}
          onChange={(e) => {
            setText(e.target.value);
            e.target.style.height = "auto";
            e.target.style.height = Math.min(e.target.scrollHeight, 160) + "px";
          }}
          onKeyDown={onKey}
          placeholder="Ask about specs, BOM, quotes, drawings..."
          className="flex-1 resize-none rounded-lg border border-slate-300 px-3 py-2 text-sm outline-none focus:border-brand-500 focus:ring-1 focus:ring-brand-500"
          rows={1}
          disabled={disabled}
        />
        <button
          onClick={send}
          disabled={disabled || !text.trim()}
          className="rounded-lg bg-brand-600 px-3 py-2 text-white transition hover:bg-brand-700 disabled:opacity-40"
        >
          {disabled ? <Loader2 className="h-4 w-4 animate-spin" /> : <Send className="h-4 w-4" />}
        </button>
      </div>
      {provider && (
        <div className="mt-1 text-xs text-slate-400">
          {provider} / {model}
        </div>
      )}
    </div>
  );
}

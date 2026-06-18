import { useEffect, useRef } from "react";
import { useChatStore } from "../store/chat";
import { StreamingMessage } from "./StreamingMessage";
import { MessageInput } from "./MessageInput";
import { api } from "../api/client";

interface Props {
  provider?: string;
  model?: string;
}

export function ChatWindow({ provider, model }: Props) {
  const {
    messages,
    conversationId,
    project,
    streaming,
    activeToolCall,
    addUserMessage,
    startAssistantMessage,
    appendToken,
    addToolCall,
    finalizeAssistant,
  } = useChatStore();
  const bottomRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, activeToolCall]);

  const send = async (text: string) => {
    addUserMessage(text);
    const assistantId = startAssistantMessage();

    try {
      for await (const ev of api.chatStream(text, conversationId ?? undefined, project)) {
        switch (ev.type) {
          case "token":
            appendToken(assistantId, ev.text);
            break;
          case "tool_call":
            addToolCall(ev.name);
            break;
          case "done":
            finalizeAssistant(assistantId, ev.result);
            break;
          case "error":
            appendToken(assistantId, `\n\n**Error:** ${ev.message}`);
            finalizeAssistant(assistantId, {
              answer: `Error: ${ev.message}`,
              evidence: [],
              engineering_notes: "",
              verified: false,
              conversation_id: conversationId || "",
              tool_calls: [],
            });
            break;
        }
      }
    } catch (e) {
      appendToken(assistantId, `\n\n**Connection error:** ${String(e)}`);
    }
  };

  return (
    <div className="flex h-full flex-col">
      <div className="flex-1 overflow-y-auto">
        {messages.length === 0 ? (
          <div className="flex h-full items-center justify-center p-8 text-center">
            <div className="max-w-md space-y-3">
              <h2 className="text-xl font-semibold text-slate-700">SwitchScope Copilot</h2>
              <p className="text-sm text-slate-500">
                Ask about MV switchgear specs, BOM, quotes, drawings, or engineering notes.
                Answers are grounded in your project documents with verified citations.
              </p>
              <div className="rounded-lg bg-slate-50 p-3 text-left text-xs text-slate-600">
                <p className="font-medium">Try asking:</p>
                <ul className="mt-1 list-disc pl-4 space-y-0.5">
                  <li>"What is the rated voltage of the switchgear?"</li>
                  <li>"Show me the busbar rating from the BOM"</li>
                  <li>"What standards does this project comply with?"</li>
                </ul>
              </div>
            </div>
          </div>
        ) : (
          messages.map((m) => <StreamingMessage key={m.id} message={m} />)
        )}
        <div ref={bottomRef} />
      </div>
      <MessageInput onSend={send} disabled={streaming} provider={provider} model={model} />
    </div>
  );
}

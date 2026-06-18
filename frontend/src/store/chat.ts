import { create } from "zustand";
import type {
  ChatResult,
  Citation,
  ConversationMessage,
} from "../api/client";

export interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  sources: Citation[];
  verified: boolean;
  toolCalls: string[];
  streaming: boolean;
}

interface ChatState {
  messages: ChatMessage[];
  conversationId: string | null;
  project: string;
  streaming: boolean;
  activeToolCall: string | null;

  setConversationId: (id: string | null) => void;
  setProject: (project: string) => void;
  addUserMessage: (text: string) => string;
  startAssistantMessage: () => string;
  appendToken: (id: string, text: string) => void;
  addToolCall: (name: string) => void;
  finalizeAssistant: (id: string, result: ChatResult) => void;
  loadHistory: (messages: ConversationMessage[], conversationId: string) => void;
  clear: () => void;
}

export const useChatStore = create<ChatState>((set) => ({
  messages: [],
  conversationId: null,
  project: "default",
  streaming: false,
  activeToolCall: null,

  setConversationId: (id) => set({ conversationId: id }),
  setProject: (project) => set({ project, conversationId: null, messages: [] }),

  addUserMessage: (text) => {
    const id = crypto.randomUUID();
    set((s) => ({
      messages: [...s.messages, { id, role: "user", content: text, sources: [], verified: true, toolCalls: [], streaming: false }],
    }));
    return id;
  },

  startAssistantMessage: () => {
    const id = crypto.randomUUID();
    set((s) => ({
      messages: [
        ...s.messages,
        { id, role: "assistant", content: "", sources: [], verified: true, toolCalls: [], streaming: true },
      ],
      streaming: true,
    }));
    return id;
  },

  appendToken: (id, text) =>
    set((s) => ({
      messages: s.messages.map((m) =>
        m.id === id ? { ...m, content: m.content + text } : m,
      ),
    })),

  addToolCall: (name) => set({ activeToolCall: name }),

  finalizeAssistant: (id, result) =>
    set((s) => ({
      messages: s.messages.map((m) =>
        m.id === id
          ? {
              ...m,
              content: result.answer,
              sources: result.evidence,
              verified: result.verified,
              toolCalls: result.tool_calls,
              streaming: false,
            }
          : m,
      ),
      streaming: false,
      activeToolCall: null,
      conversationId: result.conversation_id,
    })),

  loadHistory: (messages, conversationId) =>
    set({
      conversationId,
      messages: messages.map((m) => ({
        id: m.id,
        role: m.role as "user" | "assistant",
        content: m.content,
        sources: m.sources,
        verified: m.sources.every((s) => s.verified),
        toolCalls: [],
        streaming: false,
      })),
    }),

  clear: () => set({ messages: [], conversationId: null, streaming: false, activeToolCall: null }),
}));

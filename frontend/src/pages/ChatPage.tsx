import { useEffect, useState } from "react";
import { MessageSquarePlus } from "lucide-react";
import { useChatStore } from "../store/chat";
import {
  api,
  type HealthResponse,
  type DocumentsListResponse,
  type ConversationSummary,
} from "../api/client";
import { ChatWindow } from "../components/ChatWindow";
import { DocumentSidebar } from "../components/DocumentSidebar";
import { UploadPanel } from "../components/UploadPanel";
import { SyncButton } from "../components/SyncButton";
import { ConversationsSidebar } from "../components/ConversationsSidebar";
import { ProjectSelector } from "../components/ProjectSelector";

export function ChatPage() {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [docs, setDocs] = useState<DocumentsListResponse | undefined>();
  const [conversations, setConversations] = useState<ConversationSummary[] | undefined>();
  const [docsLoading, setDocsLoading] = useState(true);
  const { conversationId, setConversationId, loadHistory, clear, project, setProject } = useChatStore();

  const refreshAll = async () => {
    setDocsLoading(true);
    try {
      const [h, d, c] = await Promise.all([
        api.health(project),
        api.listDocuments(project),
        api.listConversations(50, project),
      ]);
      setHealth(h);
      setDocs(d);
      setConversations(c);
    } catch (e) {
      console.error("refresh failed", e);
    } finally {
      setDocsLoading(false);
    }
  };

  useEffect(() => {
    refreshAll();
    const t = setInterval(refreshAll, 10000);
    return () => clearInterval(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [project]);

  const selectConversation = async (id: string) => {
    const conv = await api.getConversation(id);
    loadHistory(conv.messages, conv.id);
  };
  const deleteConversation = async (id: string) => {
    await api.deleteConversation(id);
    if (conversationId === id) clear();
    refreshAll();
  };
  const deleteDocument = async (fileName: string, docType?: string) => {
    await api.deleteDocument(fileName, docType, project);
    refreshAll();
  };
  const uploadFile = async (file: File, docType: string) => {
    await api.upload(file, docType, project);
    setTimeout(refreshAll, 1500);
  };
  const sync = async () => {
    const { job_id } = await api.sync(project);
    setTimeout(refreshAll, 2000);
    return job_id;
  };
  const newConversation = () => {
    clear();
    setConversationId(null);
  };

  return (
    <div className="flex h-full">
      {/* Sidebar */}
      <aside className="flex w-72 shrink-0 flex-col border-r border-slate-200 bg-white">
        {/* Project selector */}
        <div className="border-b border-slate-200 p-3">
          <ProjectSelector currentProject={project} onChange={setProject} />
        </div>

        {/* New chat button */}
        <div className="p-3">
          <button
            onClick={newConversation}
            className="flex w-full items-center justify-center gap-2 rounded-lg bg-brand-600 px-3 py-2 text-sm font-medium text-white transition hover:bg-brand-700"
          >
            <MessageSquarePlus className="h-4 w-4" />
            New Chat
          </button>
        </div>

        {/* Scrollable content */}
        <div className="flex-1 space-y-6 overflow-y-auto p-3">
          <ConversationsSidebar
            conversations={conversations}
            activeId={conversationId}
            onSelect={selectConversation}
            onDelete={deleteConversation}
          />

          <div className="border-t border-slate-200 pt-4">
            <DocumentSidebar documents={docs} loading={docsLoading} onDelete={deleteDocument} />
          </div>

          <div className="border-t border-slate-200 pt-4">
            <UploadPanel onUpload={uploadFile} />
          </div>

          <div className="border-t border-slate-200 pt-4">
            <SyncButton onSync={sync} />
          </div>
        </div>

        {/* Footer */}
        <div className="border-t border-slate-200 p-3 text-xs text-slate-400">
          <div className="flex items-center gap-2">
            <span className="h-2 w-2 rounded-full bg-emerald-500" />
            {health ? `${health.llm_provider} / ${health.llm_model}` : "Loading..."}
          </div>
        </div>
      </aside>

      {/* Main chat */}
      <main className="flex-1 overflow-hidden bg-slate-50">
        <ChatWindow provider={health?.llm_provider} model={health?.llm_model} />
      </main>
    </div>
  );
}

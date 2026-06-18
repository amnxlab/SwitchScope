import { useState } from "react";
import { MessageSquare, Settings as SettingsIcon } from "lucide-react";
import { ChatPage } from "./pages/ChatPage";
import { SettingsPage } from "./pages/SettingsPage";
import { useTheme } from "./hooks/useTheme";

type View = "chat" | "settings";

export default function App() {
  const [view, setView] = useState<View>("chat");
  useTheme();

  return (
    <div className="app-shell flex h-screen w-screen flex-col overflow-hidden">
      {/* Top header */}
      <header className="flex h-14 shrink-0 items-center justify-between border-b border-slate-200 bg-white px-4">
        <div className="flex items-center gap-3">
          <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-brand-600 text-white">
            <MessageSquare className="h-4 w-4" />
          </div>
          <h1 className="text-lg font-semibold text-slate-800">SwitchScope</h1>
        </div>
        <button
          onClick={() => setView(view === "chat" ? "settings" : "chat")}
          className="flex items-center gap-2 rounded-md px-3 py-1.5 text-sm font-medium text-slate-600 hover:bg-slate-100"
          title={view === "chat" ? "Settings" : "Back to chat"}
        >
          <SettingsIcon className="h-4 w-4" />
          {view === "chat" ? "Settings" : "Chat"}
        </button>
      </header>

      {/* Main content */}
      <main className="flex-1 overflow-hidden">
        {view === "chat" ? <ChatPage /> : <SettingsPage />}
      </main>
    </div>
  );
}

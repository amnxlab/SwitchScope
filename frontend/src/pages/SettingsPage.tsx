import { useEffect, useMemo, useState } from "react";
import { AlertCircle, Check, ChevronDown, Eye, EyeOff, Loader2, Moon, Palette, Save, Sun } from "lucide-react";
import { api, type HealthResponse, type ProviderUpdate, type SettingsResponse, type Theme } from "../api/client";
import { useTheme } from "../hooks/useTheme";

type ProviderName = "openai" | "gemini" | "claude" | "opencode";

const PROVIDER_LABELS: Record<ProviderName, string> = {
  openai: "OpenAI",
  gemini: "Google Gemini",
  claude: "Anthropic Claude",
  opencode: "opencode-go (OpenAI-compatible)",
};

const THEME_ICONS: Record<Theme, typeof Sun> = {
  light: Sun,
  dark: Moon,
  midnight: Moon,
  slate: Palette,
};

const THEME_LABELS: Record<Theme, string> = {
  light: "Light",
  dark: "Dark",
  midnight: "Midnight (modern)",
  slate: "Slate (modern)",
};

export function SettingsPage() {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [settings, setSettings] = useState<SettingsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState<{ type: "success" | "error"; text: string } | null>(null);

  // Local form state
  const [provider, setProvider] = useState<ProviderName>("openai");
  const { theme: activeTheme, setTheme: setActiveTheme } = useTheme();
  const [theme, setTheme] = useState<Theme>(activeTheme);
  const [availableThemes, setAvailableThemes] = useState<Theme[]>(["light"]);
  const [availableModels, setAvailableModels] = useState<Record<string, string[]>>({});
  const [modelModes, setModelModes] = useState<Record<ProviderName, "select" | "custom">>({
    openai: "select",
    gemini: "select",
    claude: "select",
    opencode: "select",
  });
  const [models, setModels] = useState<Record<ProviderName, string>>({
    openai: "",
    gemini: "",
    claude: "",
    opencode: "",
  });
  const [baseUrls, setBaseUrls] = useState<Record<ProviderName, string>>({
    openai: "",
    gemini: "",
    claude: "",
    opencode: "",
  });
  const [keys, setKeys] = useState<Record<ProviderName, string>>({
    openai: "",
    gemini: "",
    claude: "",
    opencode: "",
  });
  const [showKey, setShowKey] = useState<Record<ProviderName, boolean>>({
    openai: false,
    gemini: false,
    claude: false,
    opencode: false,
  });

  useEffect(() => {
    loadAll();
  }, []);

  // Keep form state in sync when useTheme (localStorage/backend) changes the active theme.
  useEffect(() => {
    setTheme(activeTheme);
  }, [activeTheme]);

  async function loadAll() {
    setLoading(true);
    try {
      const [h, s] = await Promise.all([api.health(), api.getSettings()]);
      setHealth(h);
      applySettingsToForm(s);
      setMessage(null);
    } catch (e) {
      setMessage({ type: "error", text: `Failed to load settings: ${String(e)}` });
    } finally {
      setLoading(false);
    }
  }

  function applySettingsToForm(s: SettingsResponse) {
    setProvider(s.provider as ProviderName);
    // Apply backend theme and keep form state in sync
    if (s.theme !== activeTheme) {
      setActiveTheme(s.theme);
    }
    setTheme(s.theme);
    setAvailableThemes(s.available_themes);
    setAvailableModels(s.available_models);
    const nextModels = { ...models };
    const nextModelModes = { ...modelModes };
    const nextBaseUrls = { ...baseUrls };
    const nextKeys = { ...keys };
    (s.providers as ProviderName[]).forEach((name) => {
      const p = s[name];
      const known = s.available_models[name] || [];
      nextModels[name] = p.model;
      nextModelModes[name] = known.includes(p.model) ? "select" : "custom";
      nextBaseUrls[name] = p.base_url;
      // If a key is already set, leave the input empty so we don't accidentally
      // overwrite it with a masked placeholder.
      nextKeys[name] = "";
    });
    setModels(nextModels);
    setModelModes(nextModelModes);
    setBaseUrls(nextBaseUrls);
    setKeys(nextKeys);
  }

  const providerOrder: ProviderName[] = ["openai", "gemini", "claude", "opencode"];

  async function handleSave() {
    setSaving(true);
    setMessage(null);
    try {
      const payload: Parameters<typeof api.updateSettings>[0] = { provider, theme };
      providerOrder.forEach((name) => {
        const update: ProviderUpdate = {};
        if (models[name].trim()) update.model = models[name].trim();
        if (baseUrls[name].trim()) update.base_url = baseUrls[name].trim();
        if (keys[name].trim()) update.api_key = keys[name].trim();
        if (Object.keys(update).length > 0) {
          payload[name] = update;
        }
      });
      const s = await api.updateSettings(payload);
      setSettings(s);
      applySettingsToForm(s);
      // Refresh health so the new provider/key status is reflected
      const h = await api.health();
      setHealth(h);
      setMessage({ type: "success", text: "Settings saved successfully." });
    } catch (e) {
      setMessage({ type: "error", text: `Save failed: ${String(e)}` });
    } finally {
      setSaving(false);
    }
  }

  const statusPill = useMemo(() => {
    if (!health) return null;
    const colors =
      health.status === "ok"
        ? "bg-emerald-100 text-emerald-800"
        : health.status === "degraded"
          ? "bg-amber-100 text-amber-800"
          : "bg-rose-100 text-rose-800";
    return (
      <span className={`inline-flex items-center rounded-full px-2.5 py-0.5 text-xs font-medium ${colors}`}>
        {health.status}
      </span>
    );
  }, [health]);

  if (loading && !settings) {
    return (
      <div className="flex h-full items-center justify-center">
        <Loader2 className="h-6 w-6 animate-spin text-slate-400" />
      </div>
    );
  }

  return (
    <div className="h-full overflow-y-auto">
      <div className="mx-auto max-w-3xl p-6 md:p-8 pb-20">
      <div className="mb-6 flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold text-slate-800">Settings</h1>
          <p className="mt-1 text-sm text-slate-500">
            Configure LLM provider and API keys. Secrets are stored server-side.
          </p>
        </div>
        {statusPill}
      </div>

      {message && (
        <div
          className={`mb-6 flex items-start gap-3 rounded-lg border p-4 text-sm ${
            message.type === "success"
              ? "border-emerald-200 bg-emerald-50 text-emerald-800"
              : "border-rose-200 bg-rose-50 text-rose-800"
          }`}
        >
          {message.type === "success" ? <Check className="mt-0.5 h-4 w-4 shrink-0" /> : <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />}
          <span>{message.text}</span>
        </div>
      )}

      <div className="space-y-6">
        {/* Theme selector */}
        <section className="settings-card rounded-lg border p-5 shadow-sm">
          <label className="block text-sm font-semibold">Appearance</label>
          <p className="text-xs opacity-70">Choose a color theme for the app.</p>
          <div className="relative mt-3">
            <select
              value={theme}
              onChange={(e) => {
                const next = e.target.value as Theme;
                setTheme(next);
                setActiveTheme(next);
              }}
              className="theme-select w-full appearance-none rounded-md border px-3 py-2 pr-10 text-sm focus:outline-none focus:ring-1"
            >
              {availableThemes.map((name) => (
                <option key={name} value={name}>
                  {THEME_LABELS[name]}
                </option>
              ))}
            </select>
            <ChevronDown className="pointer-events-none absolute right-3 top-1/2 h-4 w-4 -translate-y-1/2 opacity-60" />
          </div>
          <div className="mt-3 flex gap-2">
            {availableThemes.map((name) => {
              const Icon = THEME_ICONS[name];
              const active = name === theme;
              return (
                <button
                  key={name}
                  onClick={() => {
                    setTheme(name);
                    setActiveTheme(name);
                  }}
                  className={`flex items-center gap-1.5 rounded-md border px-2.5 py-1.5 text-xs font-medium transition ${
                    active ? "theme-active border-transparent" : "opacity-70 hover:opacity-100"
                  }`}
                >
                  <Icon className="h-3.5 w-3.5" />
                  {THEME_LABELS[name]}
                </button>
              );
            })}
          </div>
        </section>

        {/* Active provider selector */}
        <section className="rounded-lg border border-slate-200 bg-white p-5 shadow-sm">
          <label className="block text-sm font-semibold text-slate-700">Active LLM Provider</label>
          <p className="text-xs text-slate-500">Which provider handles chat requests.</p>
          <div className="relative mt-3">
            <select
              value={provider}
              onChange={(e) => setProvider(e.target.value as ProviderName)}
              className="w-full appearance-none rounded-md border border-slate-300 bg-white px-3 py-2 pr-10 text-sm text-slate-800 focus:border-indigo-500 focus:outline-none focus:ring-1 focus:ring-indigo-500"
            >
              {providerOrder.map((name) => (
                <option key={name} value={name}>
                  {PROVIDER_LABELS[name]}
                </option>
              ))}
            </select>
            <ChevronDown className="pointer-events-none absolute right-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
          </div>
        </section>

        {/* Per-provider cards */}
        {providerOrder.map((name) => {
          const isActive = name === provider;
          const keyLabel = settings?.[name]?.api_key_set ? "API key (set)" : "API key";
          return (
            <section
              key={name}
              className={`rounded-lg border bg-white p-5 shadow-sm transition ${
                isActive ? "border-indigo-300 ring-1 ring-indigo-100" : "border-slate-200 opacity-75"
              }`}
            >
              <div className="mb-4 flex items-center justify-between">
                <h2 className="text-sm font-semibold text-slate-700">{PROVIDER_LABELS[name]}</h2>
                {isActive && (
                  <span className="rounded-full bg-indigo-50 px-2 py-0.5 text-xs font-medium text-indigo-700">
                    active
                  </span>
                )}
              </div>

              <div className="grid gap-4 md:grid-cols-2">
                <div className="md:col-span-2">
                  <label className="block text-xs font-medium text-slate-600">Model</label>
                  {modelModes[name] === "select" ? (
                    <div className="relative mt-1">
                      <select
                        value={models[name]}
                        onChange={(e) => {
                          const value = e.target.value;
                          if (value === "__custom__") {
                            setModelModes((mm: Record<ProviderName, "select" | "custom">) => ({ ...mm, [name]: "custom" }));
                          } else {
                            setModels((m) => ({ ...m, [name]: value }));
                          }
                        }}
                        className="w-full appearance-none rounded-md border border-slate-300 bg-white px-3 py-2 pr-10 text-sm text-slate-800 focus:border-indigo-500 focus:outline-none focus:ring-1 focus:ring-indigo-500"
                      >
                        {(availableModels[name] || []).map((m) => (
                          <option key={m} value={m}>
                            {m}
                          </option>
                        ))}
                        <option value="__custom__">Other (custom model)...</option>
                      </select>
                      <ChevronDown className="pointer-events-none absolute right-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
                    </div>
                  ) : (
                    <div className="flex items-center gap-2 mt-1">
                      <input
                        type="text"
                        value={models[name]}
                        onChange={(e) => setModels((m) => ({ ...m, [name]: e.target.value }))}
                        placeholder="Enter custom model name"
                        className="flex-1 rounded-md border border-slate-300 px-3 py-2 text-sm text-slate-800 placeholder:text-slate-400 focus:border-indigo-500 focus:outline-none focus:ring-1 focus:ring-indigo-500"
                      />
                      <button
                        type="button"
                        onClick={() => setModelModes((mm: Record<ProviderName, "select" | "custom">) => ({ ...mm, [name]: "select" }))}
                        className="whitespace-nowrap rounded-md border border-slate-300 bg-white px-3 py-2 text-xs font-medium text-slate-600 hover:bg-slate-50"
                      >
                        Use list
                      </button>
                    </div>
                  )}
                </div>

                <div className="md:col-span-2">
                  <label className="block text-xs font-medium text-slate-600">{keyLabel}</label>
                  <div className="relative mt-1">
                    <input
                      type={showKey[name] ? "text" : "password"}
                      value={keys[name]}
                      onChange={(e) => setKeys((k) => ({ ...k, [name]: e.target.value }))}
                      placeholder={settings?.[name]?.api_key_set ? "•••••••• (unchanged if left blank)" : "Enter API key"}
                      className="w-full rounded-md border border-slate-300 px-3 py-2 pr-10 text-sm text-slate-800 placeholder:text-slate-400 focus:border-indigo-500 focus:outline-none focus:ring-1 focus:ring-indigo-500"
                    />
                    <button
                      type="button"
                      onClick={() => setShowKey((s) => ({ ...s, [name]: !s[name] }))}
                      className="absolute right-2 top-1/2 -translate-y-1/2 rounded p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-600"
                      title={showKey[name] ? "Hide" : "Show"}
                    >
                      {showKey[name] ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                    </button>
                  </div>
                  <p className="mt-1 text-xs text-slate-400">
                    Leave blank to keep the existing key. Keys are never sent back to the UI.
                  </p>
                </div>

                {(name === "openai" || name === "opencode") && (
                  <div className="md:col-span-2">
                    <label className="block text-xs font-medium text-slate-600">Base URL (optional)</label>
                    <input
                      type="text"
                      value={baseUrls[name]}
                      onChange={(e) => setBaseUrls((b) => ({ ...b, [name]: e.target.value }))}
                      placeholder="https://api.openai.com/v1"
                      className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm text-slate-800 placeholder:text-slate-400 focus:border-indigo-500 focus:outline-none focus:ring-1 focus:ring-indigo-500"
                    />
                  </div>
                )}
              </div>
            </section>
          );
        })}

        <div className="flex items-center justify-end gap-3">
          <button
            onClick={loadAll}
            disabled={loading}
            className="rounded-md border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
          >
            Refresh
          </button>
          <button
            onClick={handleSave}
            disabled={saving}
            className="inline-flex items-center gap-2 rounded-md bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-700 disabled:opacity-50"
          >
            {saving ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}
            Save Settings
          </button>
        </div>

        {/* Health summary */}
        <section className="rounded-lg border border-slate-200 bg-white p-5 shadow-sm">
          <h2 className="text-sm font-semibold text-slate-700">Backend Status</h2>
          {!health ? (
            <p className="mt-3 text-sm text-slate-400">Loading...</p>
          ) : (
            <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-2 text-sm">
              <dt className="text-slate-500">Status</dt>
              <dd className="font-medium capitalize">{health.status}</dd>
              <dt className="text-slate-500">ChromaDB</dt>
              <dd>{health.chromadb ? "✅ reachable" : "❌ down"}</dd>
              <dt className="text-slate-500">LLM Provider</dt>
              <dd>{health.llm_provider}</dd>
              <dt className="text-slate-500">LLM Model</dt>
              <dd>{health.llm_model}</dd>
              <dt className="text-slate-500">API Key</dt>
              <dd>{health.llm_key_configured ? "✅ configured" : "⚠️ not set"}</dd>
              <dt className="text-slate-500">Embedding Model</dt>
              <dd>{health.embedding_model}</dd>
            </dl>
          )}
        </section>

        <section className="rounded-lg border border-slate-200 bg-white p-5 shadow-sm">
          <h2 className="text-sm font-semibold text-slate-700">Collection Counts</h2>
          {health && (
            <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-2 text-sm">
              {Object.entries(health.collections).map(([name, count]) => (
                <div key={name} className="contents">
                  <dt className="text-slate-500 capitalize">{name}</dt>
                  <dd>{count} chunks</dd>
                </div>
              ))}
            </dl>
          )}
        </section>
      </div>
    </div>
    </div>
  );
}

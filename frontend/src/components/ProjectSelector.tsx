import { useEffect, useRef, useState } from "react";
import { Check, ChevronDown, FolderKanban, Loader2, Plus } from "lucide-react";
import { api, type ProjectInfo } from "../api/client";

interface Props {
  currentProject: string;
  onChange: (project: string) => void;
}

export function ProjectSelector({ currentProject, onChange }: Props) {
  const [projects, setProjects] = useState<ProjectInfo[]>([]);
  const [loading, setLoading] = useState(true);
  const [open, setOpen] = useState(false);
  const [creating, setCreating] = useState(false);
  const [newName, setNewName] = useState("");
  const ref = useRef<HTMLDivElement>(null);

  const loadProjects = async () => {
    setLoading(true);
    try {
      const res = await api.listProjects();
      setProjects(res.projects);
      if (!res.projects.find((p) => p.name === currentProject)) {
        onChange(res.default);
      }
    } catch (e) {
      console.error("failed to load projects", e);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadProjects();
  }, []);

  useEffect(() => {
    const handleClick = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", handleClick);
    return () => document.removeEventListener("mousedown", handleClick);
  }, []);

  const createProject = async () => {
    const name = newName.trim();
    if (!name) return;
    setCreating(true);
    try {
      await api.createProject(name);
      setNewName("");
      await loadProjects();
      onChange(name);
      setOpen(false);
    } catch (e) {
      console.error("failed to create project", e);
      alert(`Failed to create project: ${String(e)}`);
    } finally {
      setCreating(false);
    }
  };

  const active = projects.find((p) => p.name === currentProject);

  return (
    <div className="relative" ref={ref}>
      <button
        onClick={() => setOpen(!open)}
        className="flex w-full items-center gap-2 rounded-md border border-slate-200 bg-slate-50 px-2.5 py-1.5 text-left text-sm font-medium text-slate-700 hover:border-slate-300 hover:bg-slate-100"
      >
        <FolderKanban className="h-4 w-4 shrink-0 text-slate-500" />
        <span className="flex-1 truncate">{active?.name ?? currentProject}</span>
        {loading ? <Loader2 className="h-3.5 w-3.5 animate-spin text-slate-400" /> : <ChevronDown className="h-3.5 w-3.5 text-slate-400" />}
      </button>

      {open && (
        <div className="absolute left-0 right-0 top-full z-50 mt-1 max-h-64 overflow-y-auto rounded-md border border-slate-200 bg-white py-1 shadow-lg">
          {projects.map((p) => (
            <button
              key={p.name}
              onClick={() => {
                onChange(p.name);
                setOpen(false);
              }}
              className={`flex w-full items-center gap-2 px-3 py-2 text-left text-sm hover:bg-slate-50 ${
                p.name === currentProject ? "bg-brand-50 text-brand-700" : "text-slate-700"
              }`}
            >
              <span className="flex-1 truncate">{p.name}</span>
              {p.name === currentProject && <Check className="h-3.5 w-3.5 shrink-0" />}
            </button>
          ))}

          <div className="border-t border-slate-100 p-2">
            <div className="flex items-center gap-2">
              <input
                type="text"
                value={newName}
                onChange={(e) => setNewName(e.target.value)}
                placeholder="New project name"
                onKeyDown={(e) => e.key === "Enter" && createProject()}
                className="flex-1 rounded border border-slate-300 px-2 py-1 text-xs outline-none focus:border-brand-500"
              />
              <button
                onClick={createProject}
                disabled={creating || !newName.trim()}
                className="rounded bg-brand-600 p-1 text-white hover:bg-brand-700 disabled:opacity-50"
              >
                {creating ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Plus className="h-3.5 w-3.5" />}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

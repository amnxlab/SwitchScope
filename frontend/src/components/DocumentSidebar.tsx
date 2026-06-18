import { FileText, Trash2, Loader2 } from "lucide-react";
import type { DocumentsListResponse } from "../api/client";

interface Props {
  documents: DocumentsListResponse | undefined;
  loading: boolean;
  onDelete: (fileName: string, docType?: string) => void;
}

const LABELS: Record<string, string> = {
  specs: "Specs",
  quotes: "Quotes",
  bom: "BOM",
  drawings: "Drawings",
  notes: "Notes",
};

export function DocumentSidebar({ documents, loading, onDelete }: Props) {
  return (
    <div className="space-y-4">
      <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
        Indexed Documents
      </h3>
      {loading && <Loader2 className="h-4 w-4 animate-spin text-slate-400" />}
      {!loading && documents &&
        Object.entries(documents.collections).map(([dt, files]) => (
          <div key={dt}>
            <div className="mb-1 flex items-center justify-between">
              <span className="text-sm font-medium text-slate-700">{LABELS[dt] || dt}</span>
              <span className="text-xs text-slate-400">{files.length} file(s)</span>
            </div>
            <div className="space-y-1">
              {files.length === 0 ? (
                <p className="text-xs text-slate-300 italic">empty</p>
              ) : (
                files.map((f) => (
                  <div
                    key={f.file_name}
                    className="group flex items-center gap-2 rounded px-2 py-1 hover:bg-slate-100"
                  >
                    <FileText className="h-3.5 w-3.5 shrink-0 text-slate-400" />
                    <span className="flex-1 truncate text-xs text-slate-600">{f.file_name}</span>
                    <span className="text-xs text-slate-400">{f.chunk_count}</span>
                    <button
                      onClick={() => onDelete(f.file_name, f.doc_type)}
                      className="text-slate-300 opacity-0 transition hover:text-red-500 group-hover:opacity-100"
                      title="Remove from index"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                ))
              )}
            </div>
          </div>
        ))}
    </div>
  );
}

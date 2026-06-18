import { useRef, useState } from "react";
import { Upload, Loader2 } from "lucide-react";

interface Props {
  onUpload: (file: File, docType: string) => Promise<void>;
}

const DOC_TYPES = ["specs", "quotes", "bom", "drawings", "notes"];

export function UploadPanel({ onUpload }: Props) {
  const [docType, setDocType] = useState("specs");
  const [dragging, setDragging] = useState(false);
  const [busy, setBusy] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);

  const handleFile = async (file: File) => {
    setBusy(true);
    try {
      await onUpload(file, docType);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-2">
      <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
        Upload
      </h3>
      <select
        value={docType}
        onChange={(e) => setDocType(e.target.value)}
        className="w-full rounded border border-slate-300 px-2 py-1 text-xs"
      >
        {DOC_TYPES.map((dt) => (
          <option key={dt} value={dt}>
            {dt}
          </option>
        ))}
      </select>
      <div
        onClick={() => inputRef.current?.click()}
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDragging(false);
          if (e.dataTransfer.files[0]) handleFile(e.dataTransfer.files[0]);
        }}
        className={`cursor-pointer rounded-lg border-2 border-dashed p-4 text-center text-xs transition ${
          dragging
            ? "border-brand-500 bg-brand-50 text-brand-700"
            : "border-slate-300 text-slate-500 hover:border-slate-400"
        }`}
      >
        {busy ? (
          <Loader2 className="mx-auto h-5 w-5 animate-spin" />
        ) : (
          <>
            <Upload className="mx-auto mb-1 h-5 w-5" />
            <span>Drop file or click to upload</span>
          </>
        )}
      </div>
      <input
        ref={inputRef}
        type="file"
        className="hidden"
        onChange={(e) => e.target.files?.[0] && handleFile(e.target.files[0])}
      />
    </div>
  );
}

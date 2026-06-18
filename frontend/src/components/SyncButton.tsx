import { useEffect, useState } from "react";
import { RefreshCw, CheckCircle2, Loader2, AlertCircle } from "lucide-react";
import { api, type JobStatus } from "../api/client";

interface Props {
  onSync: () => Promise<string>;
}

export function SyncButton({ onSync }: Props) {
  const [jobId, setJobId] = useState<string | null>(null);
  const [job, setJob] = useState<JobStatus | null>(null);
  const [polling, setPolling] = useState(false);

  const trigger = async () => {
    const id = await onSync();
    setJobId(id);
    setPolling(true);
  };

  useEffect(() => {
    if (!jobId || !polling) return;
    const t = setInterval(async () => {
      try {
        const j = await api.getJob(jobId);
        setJob(j);
        if (j.status === "done" || j.status === "failed") {
          setPolling(false);
          clearInterval(t);
        }
      } catch {
        setPolling(false);
        clearInterval(t);
      }
    }, 1000);
    return () => clearInterval(t);
  }, [jobId, polling]);

  const busy = polling;
  const done = job?.status === "done";
  const failed = job?.status === "failed";

  return (
    <div className="space-y-1">
      <button
        onClick={trigger}
        disabled={busy}
        className="flex w-full items-center justify-center gap-2 rounded-lg bg-brand-600 px-3 py-2 text-sm font-medium text-white transition hover:bg-brand-700 disabled:opacity-50"
      >
        {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <RefreshCw className="h-4 w-4" />}
        Sync All
      </button>
      {job && (
        <div className="text-xs">
          {done && (
            <span className="flex items-center gap-1 text-green-600">
              <CheckCircle2 className="h-3 w-3" /> Synced ({job.progress}/{job.total})
            </span>
          )}
          {failed && (
            <span className="flex items-center gap-1 text-red-600">
              <AlertCircle className="h-3 w-3" /> Failed: {job.errors.join(", ")}
            </span>
          )}
          {busy && (
            <span className="text-slate-500">
              Progress {job?.progress ?? 0}/{job?.total ?? 5}...
            </span>
          )}
        </div>
      )}
    </div>
  );
}

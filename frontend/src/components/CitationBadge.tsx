import { CheckCircle2, AlertCircle } from "lucide-react";
import type { Citation } from "../api/client";

interface Props {
  citation: Citation;
}

export function CitationBadge({ citation }: Props) {
  const verified = citation.verified;
  return (
    <span
      className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-medium ${
        verified
          ? "bg-green-100 text-green-700"
          : "bg-amber-100 text-amber-700"
      }`}
      title={verified ? "Citation verified against retrieved documents" : "Citation could not be verified"}
    >
      {verified ? <CheckCircle2 className="h-3 w-3" /> : <AlertCircle className="h-3 w-3" />}
      {verified ? "verified" : "unverified"}
    </span>
  );
}

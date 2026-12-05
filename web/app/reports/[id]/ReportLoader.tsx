"use client";

import { Loader2 } from "lucide-react";
import { useEffect, useState } from "react";

import { ReportView } from "@/components/report/ReportView";
import { api } from "@/lib/api";
import type { IncidentReport, Sources } from "@/lib/types";

export function ReportLoader({ id }: { id: string }) {
  const [report, setReport] = useState<IncidentReport | null>(null);
  const [sources, setSources] = useState<Sources | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    api.report(id).then(setReport).catch((e) => setError(String(e)));
    api.sources(id).then(setSources).catch(() => {});
  }, [id]);
  if (error) return <p className="text-sev1">{error}</p>;
  if (!report)
    return (
      <p className="flex items-center gap-2 text-ink-300">
        <Loader2 className="h-4 w-4 animate-spin" /> Loading report…
      </p>
    );
  return <ReportView report={report} sources={sources} />;
}

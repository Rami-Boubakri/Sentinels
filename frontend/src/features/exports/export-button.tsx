"use client";

import { useState } from "react";
import { Download } from "lucide-react";
import { ApiError, download } from "@/lib/api";
import { useToast } from "@/components/ui/feedback";

/** Download button that fetches a protected export with the bearer token and saves it via a Blob URL. */
export function ExportButton({ path, filename, label, openInTab = false }: { path: string; filename: string; label: string; openInTab?: boolean }) {
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const run = async () => {
    setBusy(true);
    // Open the tab synchronously so popup blockers treat it as a user action.
    const tab = openInTab ? window.open("about:blank", "_blank") : null;
    if (tab) tab.opener = null;
    try {
      const { blob, name } = await download(path, filename);
      const url = URL.createObjectURL(blob);
      if (openInTab && tab) {
        tab.location.href = url;
      } else {
        const a = document.createElement("a");
        a.href = url;
        a.download = name;
        document.body.appendChild(a);
        a.click();
        a.remove();
        toast("success", `${name} downloaded.`);
      }
      setTimeout(() => URL.revokeObjectURL(url), 60_000);
    } catch (e) {
      tab?.close();
      toast("error", e instanceof ApiError || e instanceof Error ? e.message : "Export failed");
    } finally {
      setBusy(false);
    }
  };
  return (
    <button type="button" className="btn-secondary" onClick={run} disabled={busy} aria-busy={busy}>
      <Download className="h-4 w-4" aria-hidden="true" /> {busy ? "Preparing…" : label}
    </button>
  );
}

"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";

export default function CancelJobButton({ jobId }: { jobId: string }) {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");

  async function cancel() {
    if (busy) return;
    setBusy(true);
    setMessage("");
    try {
      const response = await fetch(`/api/jobs/${jobId}/cancel`, { method: "POST" });
      const body = await response.json();
      if (!response.ok) throw new Error(body.error || "Could not cancel this job.");
      setMessage("Cancellation requested");
      router.refresh();
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Could not cancel this job.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex flex-wrap items-center gap-3">
      <button type="button" onClick={cancel} disabled={busy} className="rounded-lg border border-rose-400/30 bg-rose-400/10 px-4 py-2 text-xs font-semibold text-rose-200 hover:bg-rose-400/20 disabled:opacity-50">
        {busy ? "Cancelling..." : "Cancel processing"}
      </button>
      {message ? <span role="status" className="text-xs text-slate-400">{message}</span> : null}
    </div>
  );
}

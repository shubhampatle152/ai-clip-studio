"use client";
import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { createClient } from "@/lib/supabase/client";

function toSeconds(value: string) {
  const parts = value.trim().split(":").map(Number);
  if (!parts.length || parts.some((n) => !Number.isFinite(n) || n < 0)) return NaN;
  return parts.reduce((total, part) => total * 60 + part, 0);
}

export default function ManualClipMakerPage() {
  const [url, setUrl] = useState("");
  const [start, setStart] = useState("00:14:20");
  const [end, setEnd] = useState("00:15:05");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const router = useRouter();

  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    let parsed: URL;
    try { parsed = new URL(url.trim()); if (parsed.protocol !== "https:") throw new Error(); }
    catch { setMessage("Enter a valid public HTTPS video link."); return; }
    const from = toSeconds(start), to = toSeconds(end);
    if (!Number.isFinite(from) || !Number.isFinite(to) || to <= from || to - from < 5 || to - from > 600) {
      setMessage("Choose a valid range between 5 seconds and 10 minutes."); return;
    }
    setBusy(true); setMessage("Submitting your exact clip...");
    const supabase = createClient();
    try {
      const { data: { user } } = await supabase.auth.getUser();
      if (!user) { router.push("/login"); return; }
      const projectName = "Manual clip · " + parsed.hostname;
      const { data: project, error: projectError } = await supabase.from("projects")
        .insert({ user_id: user.id, name: projectName }).select("id").single();
      if (projectError || !project) throw new Error(projectError?.message || "Could not create clip job.");
      const host = parsed.hostname.toLowerCase();
      const platform = host === "youtu.be" || host.endsWith("youtube.com") ? "youtube"
        : host.endsWith("twitch.tv") ? "twitch" : host.endsWith("kick.com") ? "kick" : "direct";
      const { error } = await supabase.from("jobs").insert({
        user_id: user.id, project_id: project.id, source_url: parsed.toString(),
        source_platform: platform, title: projectName, status: "queued", progress: 0,
        current_stage: "Waiting for exact-section clip worker", clip_mode: "manual",
        manual_start_seconds: from, manual_end_seconds: to
      });
      if (error) throw new Error(error.message);
      setMessage("Clip queued. Open your dashboard to track and download it.");
      router.push("/dashboard"); router.refresh();
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Could not submit the clip.");
    } finally { setBusy(false); }
  }

  return <main className="min-h-screen bg-[#09090f] px-4 py-8 text-white sm:px-6"><div className="mx-auto max-w-xl">
    <header className="mb-8 flex justify-between"><Link href="/" className="text-sm text-violet-300">← AI Clip Studio</Link><Link href="/dashboard" className="text-sm text-slate-400">My clips</Link></header>
    <section className="rounded-3xl border border-white/10 bg-white/[0.04] p-5 sm:p-8">
      <p className="text-xs font-semibold uppercase tracking-[.22em] text-violet-300">Mobile clip cutter</p>
      <h1 className="mt-3 text-3xl font-bold">Download an exact clip</h1>
      <p className="mt-2 text-sm leading-6 text-slate-400">Paste a public video link and select the start and end time. No CMD or laptop needed.</p>
      <form onSubmit={submit} className="mt-7 space-y-5">
        <div><label htmlFor="video-url" className="mb-2 block text-sm text-slate-300">Video link</label><input id="video-url" type="url" required value={url} onChange={e=>setUrl(e.target.value)} placeholder="https://www.youtube.com/watch?v=..." className="w-full rounded-xl border border-white/10 bg-black/30 px-4 py-4 text-sm outline-none focus:border-violet-400"/></div>
        <div className="grid grid-cols-2 gap-3">
          <div><label htmlFor="clip-start" className="mb-2 block text-sm text-slate-300">Start time</label><input id="clip-start" value={start} onChange={e=>setStart(e.target.value)} placeholder="00:14:20" className="w-full rounded-xl border border-white/10 bg-black/30 px-3 py-4 text-center text-lg tabular-nums outline-none focus:border-violet-400"/></div>
          <div><label htmlFor="clip-end" className="mb-2 block text-sm text-slate-300">End time</label><input id="clip-end" value={end} onChange={e=>setEnd(e.target.value)} placeholder="00:15:05" className="w-full rounded-xl border border-white/10 bg-black/30 px-3 py-4 text-center text-lg tabular-nums outline-none focus:border-violet-400"/></div>
        </div>
        <p className="text-xs text-slate-500">Format HH:MM:SS · Example: 00:14:20 to 00:15:05 = 45 seconds.</p>
        <button disabled={busy} className="w-full rounded-xl bg-violet-500 px-5 py-4 font-semibold disabled:opacity-50">{busy ? "Submitting..." : "Download exact clip"}</button>
      </form>
      {message && <p role="status" className="mt-4 rounded-xl border border-white/10 bg-black/20 p-3 text-sm text-slate-300">{message}</p>}
    </section>
    <p className="mt-5 text-center text-xs leading-5 text-slate-500">Runs on the server; no yt-dlp or FFmpeg app is needed on your phone. Platform login walls, DRM and bot checks cannot be bypassed. Only use videos you own or are authorized to clip.</p>
  </div></main>;
}
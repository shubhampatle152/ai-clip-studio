"use client";

import { FormEvent, useState } from "react";
import { useRouter } from "next/navigation";
import { createClient } from "@/lib/supabase/client";
import { LoaderCircle, Link2, Sparkles } from "lucide-react";

function platformFromUrl(value: string) {
  const host = new URL(value).hostname.toLowerCase();
  if (host === "youtube.com" || host.endsWith(".youtube.com") || host === "youtu.be") return "youtube";
  if (host === "twitch.tv" || host.endsWith(".twitch.tv")) return "twitch";
  if (host === "drive.google.com") return "google_drive";
  return "other";
}

export default function CreateProjectForm() {
  const [name, setName] = useState("");
  const [sourceUrl, setSourceUrl] = useState("");
  const [loading, setLoading] = useState(false);
  const [message, setMessage] = useState("");
  const [success, setSuccess] = useState(false);
  const router = useRouter();

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (loading) return;

    let parsed: URL;
    try {
      parsed = new URL(sourceUrl.trim());
      if (!["http:", "https:"].includes(parsed.protocol) || !parsed.hostname) {
        throw new Error("Invalid URL");
      }
    } catch {
      setSuccess(false);
      setMessage("Please enter a valid video URL starting with https://");
      return;
    }

    setLoading(true);
    setMessage("");
    setSuccess(false);

    let createdProjectId: string | null = null;
    try {
      const supabase = createClient();
      const { data: { user }, error: userError } = await supabase.auth.getUser();
      if (userError || !user) {
        setMessage("Your login session expired. Please sign in again.");
        router.push("/login");
        return;
      }

      const projectName = name.trim() || `Video project - ${new Date().toLocaleDateString()}`;
      const { data: project, error: projectError } = await supabase
        .from("projects")
        .insert({ user_id: user.id, name: projectName })
        .select("id")
        .single();

      if (projectError || !project) {
        setMessage(projectError?.message ?? "Could not create project. Please try again.");
        return;
      }
      createdProjectId = project.id;

      const { error: jobError } = await supabase.from("jobs").insert({
        user_id: user.id,
        project_id: project.id,
        source_url: parsed.toString(),
        source_platform: platformFromUrl(parsed.toString()),
        title: projectName,
        status: "queued",
        progress: 0,
        current_stage: "Waiting for video worker",
      });

      if (jobError) {
        const { error: cleanupError } = await supabase.from("projects").delete().eq("id", project.id);
        createdProjectId = null;
        setMessage(cleanupError
          ? `${jobError.message} The empty project could not be cleaned up; it remains in your account.`
          : jobError.message);
        return;
      }

      createdProjectId = null;
      setSuccess(true);
      setMessage("Project saved and job queued. Video processing will start once the worker is connected.");
      setName("");
      setSourceUrl("");
      router.refresh();
    } catch {
      if (createdProjectId) {
        try {
          const supabase = createClient();
          await supabase.from("projects").delete().eq("id", createdProjectId);
        } catch {
          // Keep the original network error as the useful message.
        }
      }
      setMessage("A network or server error interrupted saving. Check your connection and refresh before trying again.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <form onSubmit={submit} className="mt-6 space-y-4">
      <div><label htmlFor="project-name" className="mb-2 block text-xs font-medium text-slate-400">Project name (optional)</label><input id="project-name" value={name} onChange={(e)=>setName(e.target.value)} maxLength={80} placeholder="My stream highlights" className="w-full rounded-xl border border-white/10 bg-black/20 px-4 py-3 text-sm text-white outline-none placeholder:text-slate-600 focus:border-violet-400"/></div>
      <div><label htmlFor="source-url" className="mb-2 block text-xs font-medium text-slate-400">Video URL</label><div className="flex items-center gap-2 rounded-xl border border-white/10 bg-black/20 px-3 focus-within:border-violet-400"><Link2 size={17} className="shrink-0 text-slate-500"/><input id="source-url" type="url" required value={sourceUrl} onChange={(e)=>setSourceUrl(e.target.value)} placeholder="https://..." className="min-w-0 flex-1 bg-transparent py-3 text-sm text-white outline-none placeholder:text-slate-600"/></div><p className="mt-2 text-[11px] leading-5 text-slate-600">Add a video you own or have permission to process. Links can be saved now; automatic downloading and clipping will be enabled with the worker.</p></div>
      <button disabled={loading} className="flex w-full items-center justify-center gap-2 rounded-xl bg-violet-500 px-5 py-3 text-sm font-semibold text-white transition hover:bg-violet-400 disabled:cursor-not-allowed disabled:opacity-60">{loading ? <LoaderCircle size={17} className="animate-spin"/> : <Sparkles size={17}/>} {loading ? "Saving project..." : "Save project & queue job"}</button>
      {message && <p role="status" aria-live="polite" className={`rounded-xl border p-3 text-xs leading-5 ${success ? "border-emerald-400/20 bg-emerald-400/5 text-emerald-200" : "border-rose-400/20 bg-rose-400/5 text-rose-200"}`}>{message}</p>}
    </form>
  );
}

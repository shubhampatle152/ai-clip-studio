"use client";

import { FormEvent, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { createClient } from "@/lib/supabase/client";
import { LoaderCircle, Link2, Sparkles, UploadCloud, Film } from "lucide-react";

const MAX_FILE_BYTES = 50 * 1024 * 1024;
const ALLOWED_TYPES = ["video/mp4", "video/webm", "video/quicktime"];

function platformFromUrl(value: string) {
  const host = new URL(value).hostname.toLowerCase();
  if (host === "youtube.com" || host.endsWith(".youtube.com") || host === "youtu.be") return "youtube";
  if (host === "twitch.tv" || host.endsWith(".twitch.tv")) return "twitch";
  if (host === "kick.com" || host.endsWith(".kick.com")) return "kick";
  if (host === "drive.google.com") return "google_drive";
  return "other";
}

function safeFileName(value: string) {
  return value.normalize("NFKD").replace(/[^a-zA-Z0-9._-]/g, "-").replace(/-+/g, "-").slice(-100);
}

export default function CreateProjectForm() {
  const [name, setName] = useState("");
  const [sourceUrl, setSourceUrl] = useState("");
  const [fallbackSourceUrl, setFallbackSourceUrl] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [loading, setLoading] = useState(false);
  const [message, setMessage] = useState("");
  const [success, setSuccess] = useState(false);
  const fileInput = useRef<HTMLInputElement>(null);
  const router = useRouter();

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (loading) return;

    const urlValue = sourceUrl.trim();
    const fallbackValue = fallbackSourceUrl.trim();
    if ((!file && !urlValue) || (file && urlValue)) {
      setSuccess(false);
      setMessage("Choose either a video file or a video link, not both.");
      return;
    }

    let parsed: URL | null = null;
    let fallbackParsed: URL | null = null;
    if (!file) {
      try {
        parsed = new URL(urlValue);
        if (!["http:", "https:"].includes(parsed.protocol) || !parsed.hostname) throw new Error("Invalid URL");
      } catch {
        setSuccess(false);
        setMessage("Please enter a valid video URL starting with https://");
        return;
      }
      if (fallbackValue) {
        try {
          fallbackParsed = new URL(fallbackValue);
          if (fallbackParsed.protocol !== "https:" || !fallbackParsed.hostname || fallbackParsed.toString() === parsed?.toString()) throw new Error("Invalid backup URL");
        } catch {
          setSuccess(false);
          setMessage("Please enter a different backup video link starting with https://");
          return;
        }
      }
    }

    if (file && !ALLOWED_TYPES.includes(file.type)) {
      setSuccess(false);
      setMessage("Please choose an MP4, WebM or MOV video file.");
      return;
    }
    if (file && file.size > MAX_FILE_BYTES) {
      setSuccess(false);
      setMessage("This file is larger than 50 MB. Please choose a smaller video for now.");
      return;
    }
    if (file && file.size === 0) {
      setSuccess(false);
      setMessage("The selected video file is empty. Please choose another file.");
      return;
    }

    setLoading(true);
    setMessage("");
    setSuccess(false);

    let createdProjectId: string | null = null;
    let uploadedPath: string | null = null;
    let supabase: ReturnType<typeof createClient> | null = null;

    try {
      supabase = createClient();
      const { data: { user }, error: userError } = await supabase.auth.getUser();
      if (userError || !user) {
        setMessage("Your login session expired. Please sign in again.");
        router.push("/login");
        return;
      }

      const projectName = name.trim() || (file ? file.name.replace(/\.[^.]+$/, "") : "Video project");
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

      let jobSource: string;
      let sourcePlatform: string;
      if (file) {
        uploadedPath = `${user.id}/${project.id}/${crypto.randomUUID()}-${safeFileName(file.name)}`;
        const { error: uploadError } = await supabase.storage
          .from("source-videos")
          .upload(uploadedPath, file, { contentType: file.type, upsert: false });
        if (uploadError) {
          await supabase.from("projects").delete().eq("id", project.id);
          createdProjectId = null;
          setMessage(uploadError.message.includes("Bucket not found")
            ? "Video storage is not available yet. Please try again in a moment."
            : `Video upload failed: ${uploadError.message}`);
          return;
        }
        jobSource = `storage://${uploadedPath}`;
        sourcePlatform = "upload";
      } else {
        jobSource = parsed!.toString();
        sourcePlatform = platformFromUrl(jobSource);
      }

      const { error: jobError } = await supabase.from("jobs").insert({
        user_id: user.id,
        project_id: project.id,
        source_url: jobSource,
        fallback_source_url: fallbackParsed?.toString() ?? null,
        source_platform: sourcePlatform,
        title: projectName,
        status: "queued",
        progress: 0,
        current_stage: "Waiting for video worker",
      });

      if (jobError) {
        if (uploadedPath) await supabase.storage.from("source-videos").remove([uploadedPath]);
        const { error: cleanupError } = await supabase.from("projects").delete().eq("id", project.id);
        createdProjectId = null;
        uploadedPath = null;
        setMessage(cleanupError
          ? `${jobError.message} The empty project could not be cleaned up; it remains in your account.`
          : jobError.message);
        return;
      }

      createdProjectId = null;
      uploadedPath = null;
      setSuccess(true);
      setMessage(file
        ? "Video uploaded and queued. The processing worker will analyze it automatically. Track progress in your dashboard."
        : "Project saved and queued. The processing worker will analyze it automatically. Track progress in your dashboard.");
      setName("");
      setSourceUrl("");
      setFallbackSourceUrl("");
      setFile(null);
      if (fileInput.current) fileInput.current.value = "";
      router.refresh();
      router.push("/dashboard");
    } catch {
      if (supabase && uploadedPath) {
        try { await supabase.storage.from("source-videos").remove([uploadedPath]); } catch { /* preserve original error */ }
      }
      if (supabase && createdProjectId) {
        try { await supabase.from("projects").delete().eq("id", createdProjectId); } catch { /* preserve original error */ }
      }
      setMessage("A network or server error interrupted saving. Check your connection and refresh before trying again.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <form onSubmit={submit} className="mt-6 space-y-4">
      <div><label htmlFor="project-name" className="mb-2 block text-xs font-medium text-slate-400">Project name (optional)</label><input id="project-name" value={name} onChange={(e)=>setName(e.target.value)} maxLength={80} placeholder="My stream highlights" className="w-full rounded-xl border border-white/10 bg-black/20 px-4 py-3 text-sm text-white outline-none placeholder:text-slate-600 focus:border-violet-400"/></div>
      <div>
        <label htmlFor="source-file" className="mb-2 block text-xs font-medium text-slate-400">Upload a video (MP4, WebM or MOV · max 50 MB)</label>
        <div className="rounded-xl border border-dashed border-white/15 bg-black/20 p-4">
          <input ref={fileInput} id="source-file" type="file" accept="video/mp4,video/webm,video/quicktime" onChange={(e)=>{setFile(e.target.files?.[0] ?? null);if(e.target.files?.[0])setSourceUrl("");}} className="block w-full text-xs text-slate-400 file:mr-3 file:rounded-lg file:border-0 file:bg-violet-500/15 file:px-3 file:py-2 file:text-xs file:font-semibold file:text-violet-200"/>
          {file && <p className="mt-2 flex items-center gap-2 text-xs text-emerald-300"><Film size={14}/>{file.name} · {(file.size / (1024 * 1024)).toFixed(1)} MB</p>}
        </div>
      </div>
      <div className="flex items-center gap-3 text-[10px] uppercase tracking-widest text-slate-600"><span className="h-px flex-1 bg-white/10"/><span>or use a link</span><span className="h-px flex-1 bg-white/10"/></div>
      <div><label htmlFor="source-url" className="mb-2 block text-xs font-medium text-slate-400">Video URL</label><div className="flex items-center gap-2 rounded-xl border border-white/10 bg-black/20 px-3 focus-within:border-violet-400"><Link2 size={17} className="shrink-0 text-slate-500"/><input id="source-url" type="url" value={sourceUrl} onChange={(e)=>{setSourceUrl(e.target.value);if(e.target.value.trim()){setFile(null);if(fileInput.current)fileInput.current.value="";}}} placeholder="YouTube / Twitch / Kick VOD link or direct MP4 URL" className="min-w-0 flex-1 bg-transparent py-3 text-sm text-white outline-none placeholder:text-slate-600"/></div><p className="mt-2 text-[11px] leading-5 text-slate-600">Use only videos you own or have permission to process. Public YouTube, Twitch or Kick VOD links are accepted for best-effort server processing; active live streams and private/login-restricted videos are not supported. You can also use a direct HTTPS MP4/WebM/MOV link. You do not need to download the source video to your phone.</p></div>
      <div><label htmlFor="fallback-source-url" className="mb-2 block text-xs font-medium text-slate-400">Backup video link (optional)</label><div className="flex items-center gap-2 rounded-xl border border-white/10 bg-black/20 px-3 focus-within:border-violet-400"><Link2 size={17} className="shrink-0 text-slate-500"/><input id="fallback-source-url" type="url" value={fallbackSourceUrl} onChange={(e)=>setFallbackSourceUrl(e.target.value)} placeholder="Paste an alternate Twitch / Kick / direct video link" className="min-w-0 flex-1 bg-transparent py-3 text-sm text-white outline-none placeholder:text-slate-600"/></div><p className="mt-2 text-[11px] leading-5 text-slate-600">If the first link is blocked or unavailable, the worker automatically tries this alternate source in the same job. Use another link to content you own or are authorized to process.</p></div>
      <button disabled={loading} className="flex w-full items-center justify-center gap-2 rounded-xl bg-violet-500 px-5 py-3 text-sm font-semibold text-white transition hover:bg-violet-400 disabled:cursor-not-allowed disabled:opacity-60">{loading ? <LoaderCircle size={17} className="animate-spin"/> : <UploadCloud size={17}/>} {loading ? (file ? "Uploading video..." : "Saving project...") : "Create clips from video"}</button>
      {message && <p role="status" aria-live="polite" className={`rounded-xl border p-3 text-xs leading-5 ${success ? "border-emerald-400/20 bg-emerald-400/5 text-emerald-200" : "border-rose-400/20 bg-rose-400/5 text-rose-200"}`}>{message}</p>}
    </form>
  );
}

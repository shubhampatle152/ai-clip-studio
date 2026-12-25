import Link from "next/link";
import { redirect } from "next/navigation";
import { ArrowLeft, Clapperboard, Download, Film, LoaderCircle, Video } from "lucide-react";
import CancelJobButton from "./cancel-job-button";
import ClipTools from "./clip-tools";
import { createClient } from "@/lib/supabase/server";

export const dynamic = "force-dynamic";

const statusLabel: Record<string, string> = {
  queued: "Queued", downloading: "Downloading", analyzing: "Analyzing",
  cropping: "Creating clips", captioning: "Adding captions", uploading: "Saving clips",
  completed: "Completed", failed: "Failed", cancelled: "Cancelled",
};

export default async function DashboardPage() {
  const supabase = await createClient();
  const { data: { user } } = await supabase.auth.getUser();
  if (!user) redirect("/login");

  const { data: jobs, error } = await supabase
    .from("jobs")
    .select("id, project_id, title, status, progress, current_stage, error_message, created_at")
    .eq("user_id", user.id)
    .order("created_at", { ascending: false })
    .limit(30);

  const jobIds = (jobs ?? []).map((job) => job.id);
  const { data: clips } = jobIds.length
    ? await supabase.from("clips")
        .select("id, job_id, title, description, start_seconds, end_seconds, duration_seconds, viral_score, caption_text, video_path, thumbnail_path, status")
        .eq("user_id", user.id)
        .in("job_id", jobIds)
        .order("created_at", { ascending: true })
    : { data: [] as any[] };

  const { data: feedbackRows } = (clips ?? []).length
    ? await supabase.from("clip_feedback").select("clip_id,rating").eq("user_id", user.id).in("clip_id", (clips ?? []).map((clip) => clip.id))
    : { data: [] as any[] };
  const feedbackByClip = new Map((feedbackRows ?? []).map((row) => [row.clip_id, row.rating]));

  const readyClips = await Promise.all((clips ?? []).map(async (clip) => {
    const [{ data: video }, { data: download }, { data: thumbnail }] = await Promise.all([
      supabase.storage.from("generated-clips").createSignedUrl(clip.video_path, 60 * 60),
      supabase.storage.from("generated-clips").createSignedUrl(clip.video_path, 60 * 60, { download: `ai-clip-${clip.id}.mp4` }),
      clip.thumbnail_path
        ? supabase.storage.from("clip-thumbnails").createSignedUrl(clip.thumbnail_path, 60 * 60)
        : Promise.resolve({ data: null }),
    ]);
    return { ...clip, videoUrl: video?.signedUrl ?? null, downloadUrl: download?.signedUrl ?? null, thumbnailUrl: thumbnail?.signedUrl ?? null };
  }));

  const clipsByJob = new Map<string, typeof readyClips>();
  for (const clip of readyClips) {
    const list = clipsByJob.get(clip.job_id) ?? [];
    list.push(clip);
    clipsByJob.set(clip.job_id, list);
  }

  return (
    <main className="min-h-screen px-4 py-6 sm:px-8">
      <div className="mx-auto max-w-6xl">
        <header className="flex flex-wrap items-center justify-between gap-4 border-b border-white/10 pb-5">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-violet-500/20 text-violet-300"><Clapperboard size={21}/></div>
            <div><p className="font-semibold">AI Clip Studio</p><p className="text-xs text-slate-500">Your projects and generated Shorts</p></div>
          </div>
          <Link href="/" className="inline-flex items-center gap-2 rounded-xl border border-white/10 px-4 py-2.5 text-xs text-slate-300 hover:bg-white/5"><ArrowLeft size={15}/> Create project</Link>
        </header>

        <section className="py-9">
          <p className="text-xs font-semibold uppercase tracking-[.2em] text-violet-300">Workspace</p>
          <h1 className="mt-2 text-3xl font-semibold tracking-tight">Your video projects</h1>
          <p className="mt-2 text-sm text-slate-400">Track processing and preview or download the highlights detected in your video.</p>
        </section>

        {error ? <div className="rounded-xl border border-rose-400/20 bg-rose-400/5 p-4 text-sm text-rose-200">Could not load projects: {error.message}</div> : null}
        {!jobs?.length ? (
          <div className="glass rounded-2xl p-10 text-center">
            <Film className="mx-auto text-violet-300" size={30}/>
            <h2 className="mt-4 text-lg font-semibold">No projects yet</h2>
            <p className="mt-2 text-sm text-slate-500">Create your first project to start generating Shorts.</p>
            <Link href="/#create" className="mt-5 inline-flex rounded-xl bg-violet-500 px-5 py-3 text-sm font-semibold text-white">Create a project</Link>
          </div>
        ) : <div className="space-y-5">
          {jobs.map((job) => {
            const jobClips = clipsByJob.get(job.id) ?? [];
            const completed = job.status === "completed";
            return <section key={job.id} className="glass rounded-2xl p-5 sm:p-6">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div><h2 className="font-semibold">{job.title || "Video project"}</h2><p className="mt-1 text-xs text-slate-500">{new Date(job.created_at).toLocaleString()}</p></div>
                <span className={`rounded-full border px-3 py-1.5 text-xs ${completed ? "border-emerald-400/20 bg-emerald-400/10 text-emerald-200" : job.status === "failed" ? "border-rose-400/20 bg-rose-400/10 text-rose-200" : "border-violet-400/20 bg-violet-400/10 text-violet-200"}`}>{statusLabel[job.status] ?? job.status}</span>
              </div>
              {["queued", "downloading", "analyzing", "cropping", "captioning", "uploading"].includes(job.status) ? <div className="mt-4"><CancelJobButton jobId={job.id} /></div> : null}
              <div className="mt-4">
                <div className="flex items-center justify-between text-xs text-slate-500"><span>{job.current_stage || statusLabel[job.status] || "Processing"}</span><span>{job.progress ?? 0}%</span></div>
                <div className="mt-2 h-2 overflow-hidden rounded-full bg-white/10"><div className="h-full rounded-full bg-violet-400 transition-all" style={{ width: `${Math.max(0, Math.min(100, job.progress ?? 0))}%` }}/></div>
              </div>
              {job.status === "failed" && job.error_message ? <p className="mt-3 rounded-lg bg-rose-400/5 p-3 text-xs text-rose-200">{job.error_message}</p> : null}
              {completed ? <p className="mt-3 text-xs text-emerald-200">{jobClips.length} highlight{jobClips.length === 1 ? "" : "s"} generated based on detected moments.</p> : null}
              {jobClips.length ? <div className="mt-5 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
                {jobClips.map((clip, index) => <article key={clip.id} className="overflow-hidden rounded-xl border border-white/10 bg-black/20">
                  <div className="aspect-[9/16] max-h-[360px] bg-black">
                    {clip.videoUrl ? <video controls playsInline preload="metadata" poster={clip.thumbnailUrl ?? undefined} className="h-full w-full object-contain"><source src={clip.videoUrl} type="video/mp4"/></video> : <div className="flex h-full items-center justify-center text-xs text-slate-500">Video preview unavailable</div>}
                  </div>
                  <div className="p-3">
                    <p className="text-sm font-semibold">{index + 1}. {clip.title || `Short ${index + 1}`}</p>
                    <p className="mt-1 text-xs text-slate-500">{Math.round(clip.duration_seconds ?? 0)} sec · Score {Math.round(clip.viral_score ?? 0)}</p>
                    {clip.caption_text ? <p className="mt-2 line-clamp-2 text-xs leading-5 text-slate-400">{clip.caption_text}</p> : null}
                    <ClipTools clipId={clip.id} title={clip.title ?? ""} captionText={clip.caption_text ?? ""} initialRating={feedbackByClip.get(clip.id) ?? 0} />
                    {clip.downloadUrl ? <a href={clip.downloadUrl} className="mt-3 inline-flex w-full items-center justify-center gap-2 rounded-lg bg-violet-500 px-3 py-2.5 text-xs font-semibold text-white hover:bg-violet-400"><Download size={14}/> Download MP4</a> : <p className="mt-3 text-xs text-rose-300">Download link unavailable</p>}
                  </div>
                </article>)}
              </div> : !["failed", "cancelled"].includes(job.status) ? <div className="mt-5 flex items-center gap-2 text-xs text-slate-500"><LoaderCircle size={14} className="animate-spin"/> Your selected highlights will appear here as they are processed.</div> : job.status === "cancelled" ? <p className="mt-4 text-xs text-slate-400">Processing was cancelled. Any clips already completed remain available above.</p> : null}
            </section>;
          })}
        </div>}
        <footer className="py-10 text-center text-[11px] text-slate-600">Private workspace · Signed video links expire after one hour.</footer>
      </div>
    </main>
  );
}

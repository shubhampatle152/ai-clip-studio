import Link from "next/link";
import { Clapperboard, WandSparkles, Link2, Scissors, Captions, Zap, Video, Sparkles, ArrowUpRight, LogOut, UserRound, LayoutDashboard } from "lucide-react";
import { createClient } from "@/lib/supabase/server";
import CreateProjectForm from "./create-project-form";

const steps = [
  { icon: Link2, title: "Add a video", detail: "Paste a link to a video you own or are allowed to process." },
  { icon: WandSparkles, title: "Find the best moments", detail: "AI will identify engaging moments and rank them." },
  { icon: Captions, title: "Create vertical clips", detail: "Generate 9:16 clips with readable captions." },
];

export default async function Home() {
  const supabase = await createClient();
  const { data: { user } } = await supabase.auth.getUser();

  return (
    <main className="min-h-screen px-4 py-5 sm:px-8 lg:px-12">
      <div className="mx-auto max-w-7xl">
        <header className="flex flex-wrap items-center justify-between gap-4 border-b border-white/10 pb-5">
          <div className="flex items-center gap-3"><div className="flex h-10 w-10 items-center justify-center rounded-xl bg-violet-500/20 text-violet-300"><Clapperboard size={22}/></div><div><p className="font-semibold tracking-tight">AI Clip Studio</p><p className="text-xs text-slate-500">Your video, many moments</p></div></div>
          {user ? <div className="flex items-center gap-3 text-xs text-slate-400"><Link href="/dashboard" className="inline-flex items-center gap-2 rounded-lg border border-white/10 px-3 py-2 text-slate-200 hover:bg-white/5"><LayoutDashboard size={14}/> Dashboard</Link><UserRound size={15}/><span className="max-w-[170px] truncate">{user.email}</span><form action="/auth/signout" method="post"><button aria-label="Sign out" className="rounded-lg border border-white/10 px-3 py-2 hover:bg-white/5"><LogOut size={15}/></button></form></div> : <Link href="/login" className="rounded-xl border border-violet-400/30 px-4 py-2.5 text-xs font-semibold text-violet-200 hover:bg-violet-400/10">Sign in</Link>}
        </header>
        <section className="grid gap-10 py-12 lg:grid-cols-[1.1fr_.9fr] lg:items-center lg:py-20">
          <div><div className="mb-5 inline-flex items-center gap-2 rounded-full border border-violet-400/20 bg-violet-400/10 px-3 py-1.5 text-xs text-violet-200"><Sparkles size={14}/> AI-powered video repurposing</div><h1 className="max-w-2xl text-4xl font-semibold leading-tight tracking-tight sm:text-6xl">One long video.<br/><span className="gradient-text">More moments worth sharing.</span></h1><p className="mt-5 max-w-xl text-base leading-7 text-slate-400">Turn your streams, podcasts and recordings into vertical short-form clips. Find highlights, add captions and prepare them for social platforms.</p><div className="mt-8 flex flex-wrap gap-3"><a href="#create" className="inline-flex items-center gap-2 rounded-xl bg-violet-500 px-5 py-3 text-sm font-semibold text-white shadow-lg shadow-violet-950/40 transition hover:bg-violet-400"><WandSparkles size={17}/> Create clips <ArrowUpRight size={16}/></a><a href="#how-it-works" className="rounded-xl border border-white/10 px-5 py-3 text-sm font-medium text-slate-300 hover:bg-white/5">See how it works</a></div><div className="mt-9 flex flex-wrap gap-6 text-xs text-slate-500"><span className="flex items-center gap-2"><Video size={15}/> 9:16 vertical clips</span><span className="flex items-center gap-2"><Captions size={15}/> Animated captions</span><span className="flex items-center gap-2"><Zap size={15}/> AI highlights</span></div></div>
          <div id="create" className="glass rounded-3xl p-5 shadow-2xl shadow-black/30 sm:p-7"><div className="flex items-center justify-between"><div><p className="text-sm font-semibold">Create a new project</p><p className="mt-1 text-xs text-slate-500">Start with a video you own or have permission to use.</p></div><div className="rounded-xl bg-cyan-400/10 p-2.5 text-cyan-300"><Scissors size={20}/></div></div>{user ? <CreateProjectForm /> : <div className="mt-6 rounded-2xl border border-dashed border-white/15 bg-black/20 p-5 text-center"><p className="text-sm font-medium">Sign in to start creating</p><p className="mt-2 text-xs text-slate-500">Your projects will be saved privately to your account.</p><Link href="/login" className="mt-4 inline-flex rounded-xl bg-violet-500 px-5 py-3 text-sm font-semibold text-white">Sign in / Create account</Link></div>}<p className="mt-4 text-[11px] leading-5 text-slate-600">Only process videos you own or are authorized to use. The source URL and processing job are saved securely. Your processing status and generated Shorts appear in the dashboard.</p></div>
        </section>
        <section id="how-it-works" className="py-8"><div className="mb-6"><p className="text-xs font-semibold uppercase tracking-[.2em] text-violet-300">Simple workflow</p><h2 className="mt-2 text-2xl font-semibold tracking-tight">From long-form to ready-to-share</h2></div><div className="grid gap-3 md:grid-cols-3">{steps.map((step,index)=>{const Icon=step.icon;return <div key={step.title} className="glass rounded-2xl p-5"><div className="flex items-center justify-between"><div className="rounded-xl bg-violet-400/10 p-3 text-violet-300"><Icon size={20}/></div><span className="text-xs text-slate-600">0{index+1}</span></div><h3 className="mt-5 text-sm font-semibold">{step.title}</h3><p className="mt-2 text-xs leading-6 text-slate-500">{step.detail}</p></div>})}</div></section>
        <footer className="py-8 text-center text-[11px] text-slate-600">AI Clip Studio · Private workspace · Authorized content only.</footer>
      </div>
    </main>
  );
}

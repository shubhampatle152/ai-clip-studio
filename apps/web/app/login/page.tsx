"use client";

import { FormEvent, useState } from "react";
import Link from "next/link";
import { createClient } from "@/lib/supabase/client";
import { Clapperboard, LoaderCircle, Mail } from "lucide-react";

export default function LoginPage() {
  const [email, setEmail] = useState("");
  const [loading, setLoading] = useState(false);
  const [message, setMessage] = useState("");

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const normalizedEmail = email.trim().toLowerCase();
    if (!normalizedEmail) {
      setMessage("Please enter your email address.");
      return;
    }

    setLoading(true);
    setMessage("");
    try {
      const supabase = createClient();
      const { error } = await supabase.auth.signInWithOtp({
        email: normalizedEmail,
        options: {
          emailRedirectTo: "https://ai-clip-studio-shubhampatles-projects.vercel.app/auth/confirm",
        },
      });

      if (error) {
        const rateLimited = /rate limit|too many requests/i.test(error.message);
        setMessage(rateLimited
          ? "Supabase has temporarily limited sign-in emails. Please wait for the limit to reset before requesting one more link."
          : error.message);
      } else {
        setMessage("Magic link sent. Open the newest email on this device. The link can only be used once.");
      }
    } catch {
      setMessage("Couldn't contact the sign-in service. Check your internet connection and try again.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <main className="flex min-h-screen items-center justify-center px-4 py-10">
      <div className="glass w-full max-w-md rounded-3xl p-7 sm:p-9">
        <Link href="/" className="mb-8 inline-flex items-center gap-3">
          <span className="rounded-xl bg-violet-500/20 p-3 text-violet-300"><Clapperboard size={22}/></span>
          <span className="font-semibold">AI Clip Studio</span>
        </Link>
        <p className="text-xs font-semibold uppercase tracking-[.2em] text-violet-300">Your workspace</p>
        <h1 className="mt-3 text-3xl font-semibold">Sign in with email</h1>
        <p className="mt-3 text-sm leading-6 text-slate-400">We’ll send you a secure one-time login link. No password needed.</p>
        <form onSubmit={handleSubmit} className="mt-7 space-y-4">
          <label htmlFor="email" className="block text-xs font-medium text-slate-400">Email address</label>
          <input id="email" type="email" required autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="you@example.com" className="w-full rounded-xl border border-white/10 bg-black/20 px-4 py-3 text-sm outline-none placeholder:text-slate-600 focus:border-violet-400"/>
          <button disabled={loading} className="flex w-full items-center justify-center gap-2 rounded-xl bg-violet-500 px-4 py-3 text-sm font-semibold text-white transition hover:bg-violet-400 disabled:opacity-60">
            {loading ? <LoaderCircle className="animate-spin" size={17}/> : <Mail size={17}/>} Send magic link
          </button>
        </form>
        {message && <p role="status" aria-live="polite" className="mt-5 rounded-xl border border-white/10 bg-white/5 p-3 text-xs leading-5 text-slate-300">{message}</p>}
        <Link href="/" className="mt-7 inline-block text-xs text-slate-500 hover:text-white">← Back to home</Link>
      </div>
    </main>
  );
}

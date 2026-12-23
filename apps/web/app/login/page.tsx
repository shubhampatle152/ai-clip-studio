"use client";

import { FormEvent, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Clapperboard, LoaderCircle, LockKeyhole, Mail } from "lucide-react";
import { createClient } from "@/lib/supabase/client";

export default function LoginPage() {
  const router = useRouter();
  const [mode, setMode] = useState<"signin" | "signup">("signin");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [loading, setLoading] = useState(false);
  const [message, setMessage] = useState("");

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const normalizedEmail = email.trim().toLowerCase();
    if (!normalizedEmail || !password) {
      setMessage("Please enter your email and password.");
      return;
    }
    if (mode === "signup" && password.length < 8) {
      setMessage("Use a password with at least 8 characters.");
      return;
    }

    setLoading(true);
    setMessage("");
    try {
      const supabase = createClient();
      if (mode === "signup") {
        const { data, error } = await supabase.auth.signUp({
          email: normalizedEmail,
          password,
        });
        if (error) throw error;
        if (data.session) {
          router.replace("/");
          router.refresh();
          return;
        }
        setMessage("Account request received. If email confirmation is enabled in Supabase, you must confirm your email before signing in.");
      } else {
        const { error } = await supabase.auth.signInWithPassword({
          email: normalizedEmail,
          password,
        });
        if (error) throw error;
        router.replace("/");
        router.refresh();
        return;
      }
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Authentication failed. Please try again.");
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
        <h1 className="mt-3 text-3xl font-semibold">{mode === "signin" ? "Welcome back" : "Create your account"}</h1>
        <p className="mt-3 text-sm leading-6 text-slate-400">
          {mode === "signin" ? "Sign in with your email and password." : "Create an account using your email and a password. No magic link needed."}
        </p>
        <div className="mt-6 grid grid-cols-2 rounded-xl border border-white/10 bg-black/20 p-1">
          <button type="button" onClick={() => { setMode("signin"); setMessage(""); }} className={`rounded-lg px-3 py-2 text-sm font-medium ${mode === "signin" ? "bg-violet-500 text-white" : "text-slate-400"}`}>Sign in</button>
          <button type="button" onClick={() => { setMode("signup"); setMessage(""); }} className={`rounded-lg px-3 py-2 text-sm font-medium ${mode === "signup" ? "bg-violet-500 text-white" : "text-slate-400"}`}>Create account</button>
        </div>
        <form onSubmit={handleSubmit} className="mt-6 space-y-4">
          <div>
            <label htmlFor="email" className="mb-2 block text-xs font-medium text-slate-400">Email address</label>
            <input id="email" type="email" required autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="you@example.com" className="w-full rounded-xl border border-white/10 bg-black/20 px-4 py-3 text-sm outline-none placeholder:text-slate-600 focus:border-violet-400"/>
          </div>
          <div>
            <label htmlFor="password" className="mb-2 block text-xs font-medium text-slate-400">Password</label>
            <input id="password" type="password" required minLength={mode === "signup" ? 8 : 1} autoComplete={mode === "signin" ? "current-password" : "new-password"} value={password} onChange={(e) => setPassword(e.target.value)} placeholder={mode === "signup" ? "At least 8 characters" : "Your password"} className="w-full rounded-xl border border-white/10 bg-black/20 px-4 py-3 text-sm outline-none placeholder:text-slate-600 focus:border-violet-400"/>
          </div>
          <button disabled={loading} className="flex w-full items-center justify-center gap-2 rounded-xl bg-violet-500 px-4 py-3 text-sm font-semibold text-white transition hover:bg-violet-400 disabled:opacity-60">
            {loading ? <LoaderCircle className="animate-spin" size={17}/> : mode === "signin" ? <LockKeyhole size={17}/> : <Mail size={17}/>}
            {loading ? "Please wait…" : mode === "signin" ? "Sign in" : "Create account"}
          </button>
        </form>
        {message && <p role="status" aria-live="polite" className="mt-5 rounded-xl border border-white/10 bg-white/5 p-3 text-xs leading-5 text-slate-300">{message}</p>}
        <Link href="/" className="mt-7 inline-block text-xs text-slate-500 hover:text-white">← Back to home</Link>
      </div>
    </main>
  );
}

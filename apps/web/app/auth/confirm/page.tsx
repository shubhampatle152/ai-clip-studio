"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { createClient } from "@/lib/supabase/client";

export default function ConfirmPage() {
  const router = useRouter();
  const [message, setMessage] = useState("Verifying your sign-in link...");

  useEffect(() => {
    let active = true;
    let completed = false;
    let failureTimer: number | undefined;
    let timeout: number | undefined;
    const supabase = createClient();

    const finishSignIn = () => {
      if (!active || completed) return;
      completed = true;
      if (timeout !== undefined) window.clearTimeout(timeout);
      if (failureTimer) window.clearTimeout(failureTimer);
      setMessage("Sign-in successful. Opening your workspace...");
      router.replace("/");
      router.refresh();
    };

    const { data: { subscription } } = supabase.auth.onAuthStateChange(
      (event, session) => {
        if (session && (event === "SIGNED_IN" || event === "INITIAL_SESSION" || event === "TOKEN_REFRESHED")) {
          finishSignIn();
        }
      }
    );

    timeout = window.setTimeout(() => {
      if (!active || completed) return;
      setMessage("We couldn't verify this link. It may have expired or already been used. Please request one fresh sign-in link.");
      failureTimer = window.setTimeout(() => {
        if (active && !completed) router.replace("/login?error=confirmation");
      }, 3500);
    }, 12000);

    void supabase.auth.getSession().then(({ data, error }) => {
      if (!active || completed) return;
      if (!error && data.session) finishSignIn();
    }).catch(() => {
      // The auth-state listener and timeout provide the visible recovery path.
    });

    return () => {
      active = false;
      if (timeout !== undefined) window.clearTimeout(timeout);
      if (failureTimer) window.clearTimeout(failureTimer);
      subscription.unsubscribe();
    };
  }, [router]);

  return (
    <main className="flex min-h-screen items-center justify-center px-4">
      <div className="glass w-full max-w-md rounded-3xl p-8 text-center">
        <h1 className="text-2xl font-semibold">AI Clip Studio</h1>
        <p role="status" aria-live="polite" className="mt-4 text-sm text-slate-300">{message}</p>
      </div>
    </main>
  );
}

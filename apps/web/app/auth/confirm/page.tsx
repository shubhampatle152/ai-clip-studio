"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { createClient } from "@/lib/supabase/client";

export default function ConfirmPage() {
  const router = useRouter();
  const [message, setMessage] = useState("Verifying your sign-in link...");

  useEffect(() => {
    let active = true;
    const supabase = createClient();

    const timeout = window.setTimeout(async () => {
      const { data, error } = await supabase.auth.getSession();
      if (!active) return;
      if (!error && data.session) {
        setMessage("Sign-in successful. Opening your workspace...");
        router.replace("/");
        router.refresh();
      } else {
        setMessage("This sign-in link is invalid or has expired. Please request a new link after the email limit resets.");
        window.setTimeout(() => {
          if (active) router.replace("/login?error=confirmation");
        }, 2500);
      }
    }, 1200);

    return () => {
      active = false;
      window.clearTimeout(timeout);
    };
  }, [router]);

  return (
    <main className="flex min-h-screen items-center justify-center px-4">
      <div className="glass w-full max-w-md rounded-3xl p-8 text-center">
        <h1 className="text-2xl font-semibold">AI Clip Studio</h1>
        <p className="mt-4 text-sm text-slate-300">{message}</p>
      </div>
    </main>
  );
}

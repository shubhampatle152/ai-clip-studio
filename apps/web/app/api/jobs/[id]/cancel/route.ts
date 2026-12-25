import { NextResponse } from "next/server";
import { createClient } from "@/lib/supabase/server";

const ACTIVE = ["queued", "downloading", "analyzing", "cropping", "captioning", "uploading"];

export async function POST(_request: Request, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const supabase = await createClient();
  const { data: { user } } = await supabase.auth.getUser();
  if (!user) return NextResponse.json({ error: "Please sign in." }, { status: 401 });

  const { data, error } = await supabase
    .from("jobs")
    .update({
      status: "cancelled",
      current_stage: "Cancellation requested by user",
      error_message: "Cancelled by user.",
      heartbeat_at: new Date().toISOString(),
    })
    .eq("id", id)
    .eq("user_id", user.id)
    .in("status", ACTIVE)
    .select("id,status")
    .maybeSingle();

  if (error) return NextResponse.json({ error: error.message }, { status: 500 });
  if (!data) return NextResponse.json({ error: "This job is no longer active." }, { status: 409 });
  return NextResponse.json({ ok: true, job: data });
}

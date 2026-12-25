import { NextResponse } from "next/server";
import { createClient } from "@/lib/supabase/server";

export async function POST(request: Request, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const supabase = await createClient();
  const { data: { user } } = await supabase.auth.getUser();
  if (!user) return NextResponse.json({ error: "Please sign in." }, { status: 401 });
  let body: { rating?: unknown };
  try { body = await request.json(); } catch { return NextResponse.json({ error: "Invalid JSON." }, { status: 400 }); }
  const rating = Number(body.rating);
  if (!Number.isInteger(rating) || rating < 1 || rating > 5) return NextResponse.json({ error: "Rating must be from 1 to 5." }, { status: 400 });
  const { data: clip, error: clipError } = await supabase.from("clips").select("id,feature_vector").eq("id", id).eq("user_id", user.id).maybeSingle();
  if (clipError) return NextResponse.json({ error: clipError.message }, { status: 500 });
  if (!clip) return NextResponse.json({ error: "Clip not found." }, { status: 404 });
  const { error } = await supabase.from("clip_feedback").upsert({ clip_id: id, user_id: user.id, rating, feature_vector: clip.feature_vector ?? {}, updated_at: new Date().toISOString() }, { onConflict: "clip_id,user_id" });
  if (error) return NextResponse.json({ error: error.message }, { status: 500 });
  return NextResponse.json({ ok: true });
}

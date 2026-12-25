import { NextResponse } from "next/server";
import { createClient } from "@/lib/supabase/server";

export async function PATCH(request: Request, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const supabase = await createClient();
  const { data: { user } } = await supabase.auth.getUser();
  if (!user) return NextResponse.json({ error: "Please sign in." }, { status: 401 });
  let body: { title?: unknown; caption_text?: unknown; caption_style?: unknown };
  try { body = await request.json(); } catch { return NextResponse.json({ error: "Invalid JSON." }, { status: 400 }); }
  const title = typeof body.title === "string" ? body.title.trim().slice(0, 100) : undefined;
  const caption = typeof body.caption_text === "string" ? body.caption_text.slice(0, 5000) : undefined;
  const allowedStyles = ["bold-white-bottom", "yellow-pop", "clean-white"];
  const styleValue = typeof body.caption_style === "string" && allowedStyles.includes(body.caption_style) ? body.caption_style : "bold-white-bottom";
  if (title === undefined && caption === undefined) return NextResponse.json({ error: "No editable fields supplied." }, { status: 400 });
  const { data: clip, error: clipError } = await supabase.from("clips").select("id,base_video_path").eq("id", id).eq("user_id", user.id).maybeSingle();
  if (clipError) return NextResponse.json({ error: clipError.message }, { status: 500 });
  if (!clip) return NextResponse.json({ error: "Clip not found." }, { status: 404 });
  if (!clip.base_video_path) return NextResponse.json({ error: "This clip was created before the editable clean-master feature. New clips support caption re-rendering." }, { status: 409 });
  const { data: render, error } = await supabase.from("clip_render_jobs").insert({
    clip_id: id, user_id: user.id, title: title ?? "", caption_text: caption ?? "", caption_style: { preset: styleValue }, status: "queued"
  }).select("id,status").single();
  if (error) return NextResponse.json({ error: error.message }, { status: 500 });
  return NextResponse.json({ ok: true, render });
}

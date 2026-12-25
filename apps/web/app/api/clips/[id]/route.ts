import { NextResponse } from "next/server";
import { createClient } from "@/lib/supabase/server";

export async function PATCH(request: Request, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const supabase = await createClient();
  const { data: { user } } = await supabase.auth.getUser();
  if (!user) return NextResponse.json({ error: "Please sign in." }, { status: 401 });
  let body: { title?: unknown; caption_text?: unknown };
  try { body = await request.json(); } catch { return NextResponse.json({ error: "Invalid JSON." }, { status: 400 }); }
  const title = typeof body.title === "string" ? body.title.trim().slice(0, 100) : undefined;
  const caption = typeof body.caption_text === "string" ? body.caption_text.slice(0, 5000) : undefined;
  if (title === undefined && caption === undefined) return NextResponse.json({ error: "No editable fields supplied." }, { status: 400 });
  const update: Record<string, string> = {};
  if (title !== undefined) update.title = title;
  if (caption !== undefined) update.caption_text = caption;
  const { data, error } = await supabase.from("clips").update(update).eq("id", id).eq("user_id", user.id).select("id,title,caption_text").maybeSingle();
  if (error) return NextResponse.json({ error: error.message }, { status: 500 });
  if (!data) return NextResponse.json({ error: "Clip not found." }, { status: 404 });
  return NextResponse.json({ clip: data });
}

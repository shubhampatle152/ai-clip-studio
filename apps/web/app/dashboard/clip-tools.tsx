"use client";
import { useState } from "react";
import { Save, Star, Pencil, X } from "lucide-react";

export default function ClipTools({ clipId, title, captionText, initialRating = 0 }: { clipId: string; title: string; captionText: string; initialRating?: number }) {
  const [editing, setEditing] = useState(false);
  const [nextTitle, setNextTitle] = useState(title);
  const [nextCaption, setNextCaption] = useState(captionText);
  const [rating, setRating] = useState(initialRating);
  const [messageIsError, setMessageIsError] = useState(false);
  const [captionStyle, setCaptionStyle] = useState("bold-white-bottom");
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState("");
  async function saveEdits() {
    setSaving(true); setMessage(""); setMessageIsError(false);
    try {
      const response = await fetch(`/api/clips/${clipId}`, { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ title: nextTitle, caption_text: nextCaption, caption_style: captionStyle }) });
      const result = await response.json();
      if (!response.ok) throw new Error(result.error || "Could not save edits.");
      setEditing(false); setMessage("Caption render queued. The worker will replace the MP4 when rendering finishes.");
    } catch (error) { setMessageIsError(true); setMessage(error instanceof Error ? error.message : "Save failed."); }
    finally { setSaving(false); }
  }
  async function sendRating(value: number) {
    setRating(value); setSaving(true); setMessage(""); setMessageIsError(false);
    try {
      const response = await fetch(`/api/clips/${clipId}/feedback`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ rating: value }) });
      const result = await response.json();
      if (!response.ok) throw new Error(result.error || "Could not save rating.");
      setMessage("Rating saved — it will help improve future highlight ranking.");
    } catch (error) { setMessageIsError(true); setMessage(error instanceof Error ? error.message : "Rating failed."); }
    finally { setSaving(false); }
  }
  return <div className="mt-3 rounded-lg border border-white/10 bg-white/[.025] p-3">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <button onClick={() => setEditing(!editing)} className="inline-flex items-center gap-2 text-xs font-medium text-violet-200 hover:text-white">{editing ? <X size={14}/> : <Pencil size={14}/>} {editing ? "Close editor" : "Edit title & caption"}</button>
      <div className="flex items-center gap-1" aria-label="Rate this clip from one to five stars"><span className="mr-1 text-[10px] text-slate-500">Rate</span>{[1,2,3,4,5].map(value => <button key={value} disabled={saving} onClick={() => sendRating(value)} aria-label={`Rate ${value} out of 5`} className={`p-0.5 ${rating >= value ? "text-amber-300" : "text-slate-600"}`}><Star size={15} fill={rating >= value ? "currentColor" : "none"}/></button>)}</div>
    </div>
    {editing ? <div className="mt-3 space-y-2">
      <label className="block text-[11px] text-slate-400">Clip title</label><input value={nextTitle} onChange={e=>setNextTitle(e.target.value)} maxLength={100} className="w-full rounded-lg border border-white/10 bg-black/30 px-3 py-2 text-xs text-white outline-none focus:border-violet-400"/>
      <label className="block text-[11px] text-slate-400">Caption / transcript text</label><textarea value={nextCaption} onChange={e=>setNextCaption(e.target.value)} rows={4} maxLength={5000} className="w-full resize-y rounded-lg border border-white/10 bg-black/30 px-3 py-2 text-xs leading-5 text-white outline-none focus:border-violet-400"/>
      <label className="block text-[11px] text-slate-400">Caption style</label>
      <select value={captionStyle} onChange={e=>setCaptionStyle(e.target.value)} className="w-full rounded-lg border border-white/10 bg-slate-900 px-3 py-2 text-xs text-white outline-none focus:border-violet-400">
        <option value="bold-white-bottom">Bold white</option><option value="yellow-pop">Yellow pop</option><option value="clean-white">Clean white</option>
      </select>
      <p className="text-[10px] leading-4 text-slate-400">Save & render creates a new MP4 from the clean master, with your updated caption text and style. Text timing is distributed across the clip.</p>
      <button onClick={saveEdits} disabled={saving} className="inline-flex items-center gap-2 rounded-lg bg-violet-500 px-3 py-2 text-xs font-semibold text-white disabled:opacity-50"><Save size={13}/>{saving ? "Queueing render..." : "Save & render MP4"}</button>
    </div> : null}
    {message ? <p role="status" aria-live="polite" className={`mt-2 text-[10px] leading-4 ${messageIsError ? "text-rose-300" : "text-emerald-200"}`}>{message}</p> : null}
  </div>;
}

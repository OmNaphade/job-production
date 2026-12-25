"use server";

import { revalidatePath } from "next/cache";
import { redirect } from "next/navigation";
import { createClient } from "@/lib/supabase/server";

async function userClient() {
  const supabase = await createClient();
  const { data } = await supabase.auth.getClaims();
  const userId = data?.claims?.sub;
  if (typeof userId !== "string") redirect("/login");
  return { supabase, userId };
}

function jobId(form: FormData) {
  const value = String(form.get("job_id") ?? "");
  if (!/^[0-9a-f-]{36}$/i.test(value)) redirect("/jobs?notice=invalid-job");
  return value;
}

export async function saveJob(form: FormData) {
  const id = jobId(form);
  const { supabase, userId } = await userClient();
  const { error } = await supabase.from("saved_jobs").upsert(
    { user_id: userId, job_id: id }, { onConflict: "user_id,job_id", ignoreDuplicates: true },
  );
  revalidatePath("/jobs");
  revalidatePath("/saved");
  redirect(error ? "/jobs?notice=save-failed" : "/jobs?notice=saved");
}

export async function removeSavedJob(form: FormData) {
  const id = jobId(form);
  const { supabase } = await userClient();
  const { error } = await supabase.from("saved_jobs").delete().eq("job_id", id);
  revalidatePath("/saved");
  redirect(error ? "/saved?notice=remove-failed" : "/saved?notice=removed");
}

export async function trackApplication(form: FormData) {
  const id = jobId(form);
  const { supabase, userId } = await userClient();
  const { error } = await supabase.from("applications").upsert(
    { user_id: userId, job_id: id, status: "applied", applied_at: new Date().toISOString() },
    { onConflict: "user_id,job_id" },
  );
  revalidatePath("/jobs");
  revalidatePath("/applications");
  redirect(error ? "/jobs?notice=application-failed" : "/applications?notice=tracking-started");
}

export async function updateApplication(form: FormData) {
  const id = jobId(form);
  const status = String(form.get("status") ?? "");
  const allowed = ["saved", "applied", "interviewing", "offer", "rejected", "withdrawn"];
  if (!allowed.includes(status)) redirect("/applications?notice=invalid-status");
  const notes = String(form.get("notes") ?? "").trim();
  if (notes.length > 4000) redirect("/applications?notice=notes-too-long");
  const { supabase } = await userClient();
  const patch: { status: string; notes: string | null; applied_at?: string | null } = { status, notes: notes || null };
  if (status === "applied") patch.applied_at = new Date().toISOString();
  else if (["saved", "withdrawn"].includes(status)) patch.applied_at = null;
  const { data, error } = await supabase.from("applications").update(patch).eq("job_id", id).select("id").maybeSingle();
  revalidatePath("/applications");
  redirect(error ? "/applications?notice=update-failed" : data ? "/applications?notice=updated" : "/applications?notice=not-found");
}

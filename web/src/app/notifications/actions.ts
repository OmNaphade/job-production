"use server";

import { revalidatePath } from "next/cache";
import { redirect } from "next/navigation";
import { createClient } from "@/lib/supabase/server";

function clockValue(form: FormData, name: string) {
  const value = String(form.get(name) ?? "").trim();
  if (!value) return null;
  if (!/^([01]\d|2[0-3]):[0-5]\d$/.test(value)) throw new Error("Enter a valid quiet-hour time.");
  return value;
}

export async function saveNotificationPreferences(form: FormData) {
  const supabase = await createClient();
  const { data: claims } = await supabase.auth.getClaims();
  const userId = claims?.claims?.sub;
  if (typeof userId !== "string") redirect("/login");
  const frequency = String(form.get("frequency") ?? "daily");
  if (!["instant", "daily", "weekly", "off"].includes(frequency)) redirect("/notifications?error=Choose+a+supported+frequency.");
  const timezone = String(form.get("timezone") ?? "UTC").trim();
  try { new Intl.DateTimeFormat("en", { timeZone: timezone }); }
  catch { redirect("/notifications?error=Enter+a+valid+timezone."); }
  const minimumScore = Number(form.get("minimum_score") ?? 0);
  const maxJobs = Number(form.get("max_jobs_per_digest") ?? 20);
  const deliveryTime = String(form.get("delivery_time") ?? "09:00");
  if (!Number.isInteger(minimumScore) || minimumScore < 0 || minimumScore > 100) redirect("/notifications?error=Minimum+score+must+be+0%E2%80%93100.");
  if (!Number.isInteger(maxJobs) || maxJobs < 1 || maxJobs > 100) redirect("/notifications?error=Digest+size+must+be+1%E2%80%93100.");
  if (!/^([01]\d|2[0-3]):[0-5]\d$/.test(deliveryTime)) redirect("/notifications?error=Enter+a+valid+delivery+time.");
  let quietStart: string | null;
  let quietEnd: string | null;
  try { quietStart = clockValue(form, "quiet_start"); quietEnd = clockValue(form, "quiet_end"); }
  catch (error) { redirect(`/notifications?error=${encodeURIComponent(error instanceof Error ? error.message : "Invalid quiet hours.")}`); }
  if ((quietStart === null) !== (quietEnd === null)) redirect("/notifications?error=Set+both+quiet-hour+times+or+leave+both+empty.");
  const { error } = await supabase.from("notification_preferences").upsert({
    user_id: userId,
    enabled: form.get("enabled") === "on",
    frequency,
    delivery_time: deliveryTime,
    timezone,
    minimum_score: minimumScore,
    max_jobs_per_digest: maxJobs,
    quiet_start: quietStart,
    quiet_end: quietEnd,
  }, { onConflict: "user_id" });
  if (error) redirect("/notifications?error=Settings+could+not+be+saved.");
  revalidatePath("/notifications");
  redirect("/notifications?notice=saved");
}

"use server";

import { revalidatePath } from "next/cache";
import { redirect } from "next/navigation";
import { createClient } from "@/lib/supabase/server";

function text(form: FormData, key: string, max = 4000) {
  const value = String(form.get(key) ?? "").trim();
  if (value.length > max) throw new Error(`${key} is too long.`);
  return value;
}

function list(form: FormData, key: string, limit: number) {
  const values = text(form, key).split(",").map((item) => item.trim()).filter(Boolean);
  if (values.length > limit) throw new Error(`${key} supports at most ${limit} entries.`);
  if (values.some((item) => item.length > 100)) throw new Error(`${key} entries must be 100 characters or fewer.`);
  return [...new Set(values.map((value) => value.toLocaleLowerCase()))].map((value) =>
    values.find((item) => item.toLocaleLowerCase() === value)!,
  );
}

function numberOrNull(form: FormData, key: string, min: number, max: number) {
  const value = text(form, key, 20);
  if (!value) return null;
  const parsed = Number(value);
  if (!Number.isFinite(parsed) || parsed < min || parsed > max) throw new Error(`${key} is outside the allowed range.`);
  return parsed;
}

function readProfile(form: FormData) {
  const name = text(form, "name", 100);
  if (!name) throw new Error("Profile name is required.");
  const minExperience = numberOrNull(form, "min_experience", 0, 80);
  const maxExperience = numberOrNull(form, "max_experience", 0, 80);
  const minSalary = numberOrNull(form, "min_salary", 0, 1_000_000_000);
  const maxSalary = numberOrNull(form, "max_salary", 0, 1_000_000_000);
  if (minExperience !== null && maxExperience !== null && minExperience > maxExperience) throw new Error("Minimum experience cannot exceed maximum experience.");
  if (minSalary !== null && maxSalary !== null && minSalary > maxSalary) throw new Error("Minimum salary cannot exceed maximum salary.");
  const maxAge = numberOrNull(form, "max_age_days", 1, 365);
  const minScore = numberOrNull(form, "min_score", 0, 100) ?? 0;
  const workModes = list(form, "work_modes", 4);
  if (workModes.some((mode) => !["remote", "hybrid", "onsite", "unknown"].includes(mode))) throw new Error("Choose a supported work mode.");
  return {
    name,
    target_titles: list(form, "target_titles", 10),
    required_skills: list(form, "required_skills", 20),
    preferred_skills: list(form, "preferred_skills", 20),
    excluded_keywords: list(form, "excluded_keywords", 30),
    locations: list(form, "locations", 20),
    work_modes: workModes,
    employment_types: list(form, "employment_types", 10),
    preferred_companies: list(form, "preferred_companies", 30),
    excluded_companies: list(form, "excluded_companies", 30),
    min_experience: minExperience,
    max_experience: maxExperience,
    min_salary: minSalary,
    max_salary: maxSalary,
    salary_currency: text(form, "salary_currency", 3).toUpperCase() || null,
    max_age_days: maxAge,
    min_score: minScore,
    active: form.get("active") === "on",
  };
}

async function authenticatedClient() {
  const supabase = await createClient();
  const { data, error } = await supabase.auth.getClaims();
  const userId = data?.claims?.sub;
  if (error || typeof userId !== "string") redirect("/login");
  return { supabase, userId };
}

function finish(message?: string): never {
  revalidatePath("/dashboard");
  redirect(message ? `/dashboard?notice=${encodeURIComponent(message)}` : "/dashboard");
}

export async function createProfile(form: FormData) {
  let values: ReturnType<typeof readProfile>;
  try { values = readProfile(form); }
  catch (error) { finish(error instanceof Error ? error.message : "Check your profile settings."); }
  const { supabase, userId } = await authenticatedClient();
  const { error } = await supabase.from("search_profiles").insert({ ...values, user_id: userId });
  finish(error ? error.code === "23514" ? "You can have at most three active profiles." : error.message : "Profile created.");
}

export async function completeOnboarding(form: FormData) {
  let values: ReturnType<typeof readProfile>;
  try {
    values = readProfile(form);
    if (!values.target_titles.length && !values.required_skills.length) {
      throw new Error("Add at least one target title or required skill.");
    }
  } catch (error) {
    redirect(`/onboarding?error=${encodeURIComponent(error instanceof Error ? error.message : "Check your profile settings.")}`);
  }
  const { supabase, userId } = await authenticatedClient();
  const { error } = await supabase.from("search_profiles").insert({ ...values, user_id: userId });
  if (error) redirect(`/onboarding?error=${encodeURIComponent(error.code === "23514" ? "You can have at most three active profiles." : "Your search profile could not be saved.")}`);
  revalidatePath("/dashboard");
  redirect("/dashboard?notice=profile-created");
}

export async function updateProfile(form: FormData) {
  const id = text(form, "profile_id", 64);
  if (!/^[0-9a-f-]{36}$/i.test(id)) finish("Profile could not be found.");
  let values: ReturnType<typeof readProfile>;
  try { values = readProfile(form); }
  catch (error) { finish(error instanceof Error ? error.message : "Check your profile settings."); }
  const { supabase } = await authenticatedClient();
  const { data, error } = await supabase.from("search_profiles").update(values).eq("id", id).select("id").maybeSingle();
  finish(error ? error.code === "23514" ? "You can have at most three active profiles." : error.message : data ? "Profile updated." : "Profile could not be found.");
}

export async function deleteProfile(form: FormData) {
  const id = text(form, "profile_id", 64);
  if (!/^[0-9a-f-]{36}$/i.test(id)) finish("Profile could not be found.");
  const { supabase } = await authenticatedClient();
  const { data, error } = await supabase.from("search_profiles").delete().eq("id", id).select("id").maybeSingle();
  finish(error ? error.message : data ? "Profile deleted." : "Profile could not be found.");
}

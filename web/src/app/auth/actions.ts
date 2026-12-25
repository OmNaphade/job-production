"use server";

import { redirect } from "next/navigation";
import { createClient } from "@/lib/supabase/server";

function readCredentials(formData: FormData) {
  const email = String(formData.get("email") ?? "").trim().toLowerCase();
  const password = String(formData.get("password") ?? "");
  if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) throw new Error("Enter a valid email address.");
  if (password.length < 8 || password.length > 128) throw new Error("Password must be between 8 and 128 characters.");
  return { email, password };
}

export async function signIn(formData: FormData) {
  let values: ReturnType<typeof readCredentials>;
  try { values = readCredentials(formData); }
  catch (error) { redirect(`/login?error=${encodeURIComponent(error instanceof Error ? error.message : "Invalid credentials.")}`); }
  const supabase = await createClient();
  const { error } = await supabase.auth.signInWithPassword(values);
  if (error) redirect(`/login?error=${encodeURIComponent("Email or password was not accepted.")}`);
  redirect("/dashboard");
}

export async function signUp(formData: FormData) {
  let values: ReturnType<typeof readCredentials>;
  try { values = readCredentials(formData); }
  catch (error) { redirect(`/signup?error=${encodeURIComponent(error instanceof Error ? error.message : "Invalid credentials.")}`); }
  const supabase = await createClient();
  const redirectTo = `${process.env.NEXT_PUBLIC_SITE_URL ?? "http://localhost:3000"}/auth/confirm`;
  const { error } = await supabase.auth.signUp({ ...values, options: { emailRedirectTo: redirectTo } });
  if (error) redirect(`/signup?error=${encodeURIComponent("Account could not be created. Check the details and try again.")}`);
  redirect("/signup?notice=check-email");
}

export async function signOut() {
  const supabase = await createClient();
  await supabase.auth.signOut();
  redirect("/");
}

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
  const redirectTo = `${process.env.NEXT_PUBLIC_SITE_URL ?? "http://localhost:3000"}/auth/confirm?next=%2Fonboarding`;
  const { error } = await supabase.auth.signUp({ ...values, options: { emailRedirectTo: redirectTo } });
  if (error) redirect(`/signup?error=${encodeURIComponent("Account could not be created. Check the details and try again.")}`);
  redirect("/signup?notice=check-email");
}

export async function signInWithGoogle() {
  const supabase = await createClient();
  const redirectTo = `${process.env.NEXT_PUBLIC_SITE_URL ?? "http://localhost:3000"}/auth/callback?next=%2Fonboarding`;
  const { data, error } = await supabase.auth.signInWithOAuth({ provider: "google", options: { redirectTo } });
  if (error || !data.url) redirect(`/login?error=${encodeURIComponent("Google sign-in is unavailable. Try email and password.")}`);
  redirect(data.url);
}

export async function requestPasswordReset(formData: FormData) {
  const email = String(formData.get("email") ?? "").trim().toLowerCase();
  if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) redirect(`/forgot-password?error=${encodeURIComponent("Enter a valid email address.")}`);
  const supabase = await createClient();
  const redirectTo = `${process.env.NEXT_PUBLIC_SITE_URL ?? "http://localhost:3000"}/auth/confirm?next=%2Fauth%2Fupdate-password`;
  const { error } = await supabase.auth.resetPasswordForEmail(email, { redirectTo });
  if (error) redirect(`/forgot-password?error=${encodeURIComponent("The reset request could not be sent. Try again shortly.")}`);
  redirect("/forgot-password?notice=sent");
}

export async function updatePassword(formData: FormData) {
  const password = String(formData.get("password") ?? "");
  const confirmation = String(formData.get("confirmation") ?? "");
  if (password.length < 8 || password.length > 128) redirect(`/auth/update-password?error=${encodeURIComponent("Password must be between 8 and 128 characters.")}`);
  if (password !== confirmation) redirect(`/auth/update-password?error=${encodeURIComponent("Passwords do not match.")}`);
  const supabase = await createClient();
  const { data, error: claimsError } = await supabase.auth.getClaims();
  if (claimsError || typeof data?.claims?.sub !== "string") redirect("/login");
  const { error } = await supabase.auth.updateUser({ password });
  if (error) redirect(`/auth/update-password?error=${encodeURIComponent("Password could not be updated. Request a new reset link.")}`);
  redirect("/login?notice=password-updated");
}

export async function signOut() {
  const supabase = await createClient();
  await supabase.auth.signOut();
  redirect("/");
}

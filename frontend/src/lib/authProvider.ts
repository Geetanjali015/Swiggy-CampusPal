import type { SupabaseClient } from "@supabase/supabase-js";
import { api } from "@/lib/api";
import type { User } from "@/lib/types";
import { useAuth } from "@/store/auth";

export interface AuthConfig {
  provider: "local" | "supabase";
  supabaseUrl: string | null;
  supabaseAnonKey: string | null;
  demoLoginEnabled: boolean;
  /** Practice restaurants exist only in development; production turns them off. */
  demoCatalogue?: boolean;
}

let configPromise: Promise<AuthConfig> | null = null;
let supabase: SupabaseClient | null = null;

export function getAuthConfig(): Promise<AuthConfig> {
  configPromise ??= api<AuthConfig>("/api/auth/config");
  return configPromise;
}

async function sb(): Promise<SupabaseClient> {
  if (supabase) return supabase;
  const cfg = await getAuthConfig();
  if (cfg.provider !== "supabase" || !cfg.supabaseUrl || !cfg.supabaseAnonKey) throw new Error("Supabase Auth is not configured");
  const { createClient } = await import("@supabase/supabase-js");
  supabase = createClient(cfg.supabaseUrl, cfg.supabaseAnonKey);
  // Keep the bearer token in sync when Supabase refreshes the session.
  supabase.auth.onAuthStateChange((_evt, session) => {
    const st = useAuth.getState();
    if (session?.access_token && st.user) st.setSession(session.access_token, st.user);
    if (!session) st.clear();
  });
  return supabase;
}

async function finish(token: string): Promise<User> {
  useAuth.setState({ token });
  const me = await api<User>("/api/me");
  useAuth.getState().setSession(token, me);
  return me;
}

export async function signIn(email: string, password: string): Promise<User> {
  const cfg = await getAuthConfig();
  if (cfg.provider === "supabase") {
    const { data, error } = await (await sb()).auth.signInWithPassword({ email, password });
    if (error || !data.session) throw new Error(error?.message || "Sign-in failed");
    return finish(data.session.access_token);
  }
  const r = await api<{ token: string; user: User }>("/api/auth/login", { method: "POST", body: { email, password } });
  useAuth.getState().setSession(r.token, r.user);
  return r.user;
}

export async function signUp(name: string, email: string, password: string, campusId: number | null): Promise<User | "check-email"> {
  const cfg = await getAuthConfig();
  if (cfg.provider === "supabase") {
    const { data, error } = await (await sb()).auth.signUp({ email, password, options: { data: { name, campus_id: campusId } } });
    if (error) throw new Error(error.message);
    if (!data.session) return "check-email";
    return finish(data.session.access_token);
  }
  const r = await api<{ token: string; user: User }>("/api/auth/signup", {
    method: "POST",
    body: { name, email, password, campus_id: campusId },
  });
  useAuth.getState().setSession(r.token, r.user);
  return r.user;
}

export async function requestReset(email: string): Promise<{ message: string; devResetLink?: string }> {
  const cfg = await getAuthConfig();
  if (cfg.provider === "supabase") {
    const { error } = await (await sb()).auth.resetPasswordForEmail(email, { redirectTo: `${window.location.origin}/reset-password` });
    if (error) throw new Error(error.message);
    return { message: "If that account exists, Supabase has emailed a reset link." };
  }
  return api("/api/auth/forgot-password", { method: "POST", body: { email } });
}

export async function resetPassword(token: string | null, password: string): Promise<void> {
  const cfg = await getAuthConfig();
  if (cfg.provider === "supabase") {
    const { error } = await (await sb()).auth.updateUser({ password });
    if (error) throw new Error(error.message);
    return;
  }
  await api("/api/auth/reset-password", { method: "POST", body: { token, password } });
}

export async function signOut(): Promise<void> {
  const cfg = await getAuthConfig().catch(() => null);
  try {
    if (cfg?.provider === "supabase") await (await sb()).auth.signOut();
    else await api("/api/auth/logout", { method: "POST", body: {} });
  } catch {
    /* the local session is cleared regardless */
  }
  useAuth.getState().clear();
}

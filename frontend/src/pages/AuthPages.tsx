import { useEffect, useState, type ReactNode } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { useQuery } from "@tanstack/react-query";
import { FlaskConical, Users } from "lucide-react";
import { api, errorMessage } from "@/lib/api";
import { getAuthConfig, requestReset, resetPassword, signIn, signUp } from "@/lib/authProvider";
import { useCampuses } from "@/lib/useMe";
import { useAuth } from "@/store/auth";
import type { User } from "@/lib/types";
import { Avatar, ErrorBox, Field, Notice, Spinner } from "@/components/ui";
import { PoweredBySwiggy } from "@/components/brand";
import { Logo } from "@/components/Layout";

function useNext(): string {
  const [params] = useSearchParams();
  const next = params.get("next");
  return next && next.startsWith("/") && !next.startsWith("//") ? next : "/";
}

function AuthShell({ title, subtitle, children }: { title: string; subtitle?: ReactNode; children: ReactNode }) {
  return (
    <div className="flex min-h-screen flex-col bg-gradient-to-b from-brand-50 to-[#f7f7f8]">
      <div className="mx-auto w-full max-w-md px-4 pt-10">
        <Logo />
      </div>
      <div className="mx-auto w-full max-w-md flex-1 px-4 py-8">
        <div className="card p-6 sm:p-8">
          <h1 className="text-2xl font-extrabold tracking-tight">{title}</h1>
          {subtitle && <p className="mt-1 text-sm text-muted">{subtitle}</p>}
          <div className="mt-6">{children}</div>
        </div>
        <PoweredBySwiggy className="mt-6 w-full justify-center" />
      </div>
    </div>
  );
}

const loginSchema = z.object({
  email: z.email("Enter a valid email"),
  password: z.string().min(1, "Enter your password"),
});

export function LoginPage() {
  const navigate = useNavigate();
  const next = useNext();
  const [error, setError] = useState<unknown>(null);
  const { register, handleSubmit, formState } = useForm<z.infer<typeof loginSchema>>({ resolver: zodResolver(loginSchema) });
  const cfg = useQuery({ queryKey: ["auth-config"], queryFn: getAuthConfig });
  const demo = useQuery({
    queryKey: ["demo-users"],
    enabled: !!cfg.data?.demoLoginEnabled,
    queryFn: () => api<{ id: number; name: string; email: string; isAdmin: boolean }[]>("/api/auth/demo-users"),
  });
  const [demoBusy, setDemoBusy] = useState<number | null>(null);

  const onSubmit = handleSubmit(async (v) => {
    setError(null);
    try {
      await signIn(v.email, v.password);
      navigate(next, { replace: true });
    } catch (e) {
      setError(e);
    }
  });

  const demoLogin = async (id: number) => {
    setDemoBusy(id);
    try {
      const r = await api<{ token: string; user: User }>("/api/auth/demo-login", { method: "POST", body: { user_id: id } });
      useAuth.getState().setSession(r.token, r.user);
      navigate(next, { replace: true });
    } catch (e) {
      setError(e);
    } finally {
      setDemoBusy(null);
    }
  };

  return (
    <AuthShell title="Welcome back" subtitle="Sign in to order with your campus squad.">
      <form onSubmit={onSubmit} className="space-y-4" noValidate>
        <Field label="Email" error={formState.errors.email?.message}>
          <input className="input" type="email" autoComplete="email" {...register("email")} />
        </Field>
        <Field label="Password" error={formState.errors.password?.message}>
          <input className="input" type="password" autoComplete="current-password" {...register("password")} />
        </Field>
        {error != null && <ErrorBox error={error} />}
        <button className="btn-primary w-full" disabled={formState.isSubmitting}>
          {formState.isSubmitting && <Spinner className="h-4 w-4 text-white" />} Sign in
        </button>
        <div className="flex justify-between text-sm">
          <Link to="/forgot-password" className="font-medium text-brand">Forgot password?</Link>
          <Link to={`/signup${next !== "/" ? `?next=${encodeURIComponent(next)}` : ""}`} className="font-medium text-ink">
            Create account
          </Link>
        </div>
      </form>

      {demo.data && demo.data.length > 0 && (
        <div className="mt-8 border-t border-line pt-6">
          <p className="mb-1 flex items-center gap-1.5 text-sm font-semibold">
            <FlaskConical className="h-4 w-4 text-brand" /> Test accounts
          </p>
          <p className="mb-3 text-xs text-muted">
            One-click sign-in for local testing. Open a second browser profile to act as another squad member.
          </p>
          <div className="grid grid-cols-1 gap-2">
            {demo.data.map((u) => (
              <button key={u.id} className="flex items-center gap-3 rounded-xl border border-line px-3 py-2 text-left hover:border-brand" onClick={() => demoLogin(u.id)} disabled={demoBusy !== null}>
                <Avatar name={u.name} size={28} />
                <span className="flex-1 text-sm">
                  <span className="font-semibold">{u.name}</span>
                  {u.isAdmin && <span className="ml-2 badge bg-ink text-white">admin</span>}
                  <span className="block text-xs text-muted">{u.email}</span>
                </span>
                {demoBusy === u.id && <Spinner className="h-4 w-4" />}
              </button>
            ))}
          </div>
        </div>
      )}
    </AuthShell>
  );
}

const signupSchema = z.object({
  name: z.string().trim().min(2, "Enter your name"),
  email: z.email("Enter a valid email"),
  password: z.string().min(8, "At least 8 characters"),
  campusId: z.string().optional(),
});

export function SignupPage() {
  const navigate = useNavigate();
  const next = useNext();
  const campuses = useCampuses();
  const [error, setError] = useState<unknown>(null);
  const [checkEmail, setCheckEmail] = useState(false);
  const { register, handleSubmit, formState } = useForm<z.infer<typeof signupSchema>>({ resolver: zodResolver(signupSchema) });

  const onSubmit = handleSubmit(async (v) => {
    setError(null);
    try {
      const r = await signUp(v.name, v.email, v.password, v.campusId ? Number(v.campusId) : null);
      if (r === "check-email") setCheckEmail(true);
      else navigate(next, { replace: true });
    } catch (e) {
      setError(e);
    }
  });

  if (checkEmail)
    return (
      <AuthShell title="Check your email">
        <Notice tone="success">We sent a confirmation link. Open it, then sign in.</Notice>
        <Link className="btn-primary mt-6 w-full" to="/login">Go to sign in</Link>
      </AuthShell>
    );

  return (
    <AuthShell title="Create your account" subtitle={<span className="inline-flex items-center gap-1.5"><Users className="h-4 w-4" /> Order together, split fairly, pay once.</span>}>
      <form onSubmit={onSubmit} className="space-y-4" noValidate>
        <Field label="Full name" error={formState.errors.name?.message}>
          <input className="input" autoComplete="name" {...register("name")} />
        </Field>
        <Field label="Email" error={formState.errors.email?.message}>
          <input className="input" type="email" autoComplete="email" {...register("email")} />
        </Field>
        <Field label="Password" error={formState.errors.password?.message}>
          <input className="input" type="password" autoComplete="new-password" {...register("password")} />
        </Field>
        <Field label="Campus" hint="CamPal is currently available at SRM Institute of Science and Technology.">
          <select className="input" {...register("campusId")}>
            {campuses.data?.map((c) => (
              <option key={c.id} value={c.id}>{c.name}</option>
            ))}
          </select>
        </Field>
        {error != null && <ErrorBox error={error} />}
        <button className="btn-primary w-full" disabled={formState.isSubmitting}>
          {formState.isSubmitting && <Spinner className="h-4 w-4 text-white" />} Create account
        </button>
        <p className="text-center text-sm text-muted">
          Already have an account? <Link className="font-semibold text-brand" to={`/login${next !== "/" ? `?next=${encodeURIComponent(next)}` : ""}`}>Sign in</Link>
        </p>
      </form>
    </AuthShell>
  );
}

export function ForgotPasswordPage() {
  const [email, setEmail] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<{ message: string; devResetLink?: string } | null>(null);
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!z.email().safeParse(email).success) return setError("Enter a valid email");
    setBusy(true);
    setError(null);
    try {
      setResult(await requestReset(email));
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };
  return (
    <AuthShell title="Reset your password" subtitle="We'll issue a single-use link valid for 30 minutes.">
      {result ? (
        <div className="space-y-4">
          <Notice tone="success">{result.message}</Notice>
          {result.devResetLink && (
            <Notice tone="demo">
              Local development: no email service is configured, so the link is shown here (and in the backend log).{" "}
              <a className="font-semibold underline" href={result.devResetLink}>Open reset link</a>
            </Notice>
          )}
          <Link to="/login" className="btn-outline w-full">Back to sign in</Link>
        </div>
      ) : (
        <form onSubmit={submit} className="space-y-4" noValidate>
          <Field label="Email" error={error || undefined}>
            <input className="input" type="email" value={email} onChange={(e) => setEmail(e.target.value)} />
          </Field>
          <button className="btn-primary w-full" disabled={busy}>
            {busy && <Spinner className="h-4 w-4 text-white" />} Send reset link
          </button>
          <Link to="/login" className="block text-center text-sm font-medium text-muted">Back to sign in</Link>
        </form>
      )}
    </AuthShell>
  );
}

export function ResetPasswordPage() {
  const [params] = useSearchParams();
  const token = params.get("token");
  const navigate = useNavigate();
  const [pw, setPw] = useState("");
  const [pw2, setPw2] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState(false);
  useEffect(() => {
    if (done) {
      const t = setTimeout(() => navigate("/login"), 1500);
      return () => clearTimeout(t);
    }
  }, [done, navigate]);
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (pw.length < 8) return setError("At least 8 characters");
    if (pw !== pw2) return setError("Passwords don't match");
    setBusy(true);
    setError(null);
    try {
      await resetPassword(token, pw);
      setDone(true);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };
  return (
    <AuthShell title="Choose a new password">
      {done ? (
        <Notice tone="success">Password updated. Redirecting to sign in…</Notice>
      ) : (
        <form onSubmit={submit} className="space-y-4">
          <Field label="New password">
            <input className="input" type="password" autoComplete="new-password" value={pw} onChange={(e) => setPw(e.target.value)} />
          </Field>
          <Field label="Confirm password" error={error || undefined}>
            <input className="input" type="password" autoComplete="new-password" value={pw2} onChange={(e) => setPw2(e.target.value)} />
          </Field>
          <button className="btn-primary w-full" disabled={busy}>
            {busy && <Spinner className="h-4 w-4 text-white" />} Update password
          </button>
        </form>
      )}
    </AuthShell>
  );
}

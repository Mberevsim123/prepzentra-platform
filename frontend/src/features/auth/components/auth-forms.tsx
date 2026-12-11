"use client";

import { CircleAlert, Eye, EyeOff, MailCheck } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import * as React from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Alert, Card, Field, Input, Select } from "@/components/ui/primitives";
import { ApiError } from "@/lib/api/client";
import type { MfaCode, Region, User } from "@/lib/api/types";
import { NIGERIAN_STATES, REGIONS } from "@/lib/nigeria";
import { register, requestPasswordReset, resendVerification, resetPassword, verifyEmail } from "../api";
import { useSession } from "../session-provider";

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

/** Only same-site relative paths are accepted as post-login destinations (prevents open redirects). */
function safeNext(value: string | null): string {
  if (!value || !value.startsWith("/") || value.startsWith("//") || value.startsWith("/\\")) return "/account";
  return value;
}

function errorMessage(error: unknown, fallback: string): string {
  if (error instanceof ApiError) {
    if (error.status === 429)
      return `Too many attempts. Please wait${error.retryAfterSeconds ? ` ${Math.ceil(error.retryAfterSeconds / 60)} min` : " a moment"} and try again.`;
    return error.message;
  }
  return fallback;
}

function AuthCard({ title, description, children }: { title: string; description?: React.ReactNode; children: React.ReactNode }) {
  return (
    <Card className="p-6 sm:p-8">
      <h1 className="text-2xl font-bold text-navy-950">{title}</h1>
      {description ? <div className="mt-1.5 text-sm text-slate-600">{description}</div> : null}
      <div className="mt-6">{children}</div>
    </Card>
  );
}

function FormError({ message }: { message: string | null }) {
  if (!message) return null;
  return (
    <Alert tone="danger" icon={<CircleAlert aria-hidden />} role="alert">
      {message}
    </Alert>
  );
}

function PasswordInput(props: React.ComponentProps<typeof Input>) {
  const [visible, setVisible] = React.useState(false);
  return (
    <div className="relative">
      <Input {...props} type={visible ? "text" : "password"} className="pr-11" />
      <button
        type="button"
        onClick={() => setVisible((v) => !v)}
        className="absolute inset-y-0 right-0 flex w-11 items-center justify-center rounded-r-md text-slate-500 hover:text-navy-900"
        aria-label={visible ? "Hide password" : "Show password"}
        aria-pressed={visible}
      >
        {visible ? <EyeOff className="size-4" aria-hidden /> : <Eye className="size-4" aria-hidden />}
      </button>
    </div>
  );
}

// ------------------------------------------------------------------------------------------------ login
export function LoginForm() {
  const { signIn, completeMfa } = useSession();
  const router = useRouter();
  const params = useSearchParams();
  const next = safeNext(params.get("next"));
  const [error, setError] = React.useState<string | null>(null);
  const [busy, setBusy] = React.useState(false);
  const [step, setStep] = React.useState<"password" | "mfa">("password");

  function finish(user: User, enrollmentRequired: boolean) {
    toast.success(`Welcome back${user.full_name ? `, ${user.full_name.split(" ")[0]}` : ""}.`);
    const staff = user.roles.some((role) => role !== "customer");
    // Staff without MFA can sign in, but every admin route stays closed until they enrol: send them to set-up first,
    // then on to the admin console. Staff with no explicit destination land on the admin console, not /account.
    if (enrollmentRequired) router.replace(`/account/security?enroll=1&next=${encodeURIComponent(next === "/account" ? "/admin" : next)}`);
    else router.replace(staff && next === "/account" ? "/admin" : next);
  }

  async function onSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const email = String(data.get("email") ?? "").trim();
    const password = String(data.get("password") ?? "");
    if (!EMAIL_RE.test(email) || !password) {
      setError("Enter your email address and password.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const outcome = await signIn(email, password);
      if (outcome.kind === "mfa-required") {
        setStep("mfa");
        setBusy(false);
        return;
      }
      finish(outcome.user, outcome.mfaEnrollmentRequired);
    } catch (e) {
      setError(errorMessage(e, "We couldn't sign you in. Please try again."));
      setBusy(false);
    }
  }

  if (step === "mfa") {
    return (
      <AuthCard title="Two-step verification" description="Enter the 6-digit code from your authenticator app.">
        <MfaCodeForm
          submitLabel="Verify and sign in"
          onSubmit={async (code) => finish(await completeMfa(code), false)}
          onCancel={() => setStep("password")}
        />
      </AuthCard>
    );
  }

  return (
    <AuthCard
      title="Sign in"
      description={
        <>
          New to PrepZentra?{" "}
          <Link href={`/register${next !== "/account" ? `?next=${encodeURIComponent(next)}` : ""}`} className="font-medium text-emerald-800 underline-offset-4 hover:underline">
            Create an account
          </Link>
        </>
      }
    >
      <form onSubmit={onSubmit} noValidate className="space-y-4">
        <FormError message={error} />
        <Field id="email" label="Email address">
          <Input id="email" name="email" type="email" autoComplete="email" required />
        </Field>
        <Field id="password" label="Password">
          <PasswordInput id="password" name="password" autoComplete="current-password" required />
        </Field>
        <div className="flex justify-end">
          <Link href="/forgot-password" className="text-sm font-medium text-emerald-800 underline-offset-4 hover:underline">
            Forgot password?
          </Link>
        </div>
        <Button type="submit" size="lg" className="w-full" loading={busy}>
          Sign in
        </Button>
      </form>
    </AuthCard>
  );
}

/** 6-digit TOTP entry with a recovery-code fallback. Shared by sign-in, step-up and MFA enrolment. */
export function MfaCodeForm({
  onSubmit,
  onCancel,
  submitLabel,
  allowRecovery = true,
}: {
  onSubmit: (code: MfaCode) => Promise<unknown>;
  onCancel?: () => void;
  submitLabel: string;
  allowRecovery?: boolean;
}) {
  const [recovery, setRecovery] = React.useState(false);
  const [value, setValue] = React.useState("");
  const [error, setError] = React.useState<string | null>(null);
  const [busy, setBusy] = React.useState(false);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    const v = value.trim();
    if (!recovery && !/^\d{6}$/.test(v)) return setError("Enter the 6-digit code.");
    if (recovery && v.length < 8) return setError("Enter one of your recovery codes.");
    setBusy(true);
    setError(null);
    try {
      await onSubmit(recovery ? { recovery_code: v } : { code: v });
    } catch (e) {
      setError(errorMessage(e, "That code didn't work. Please try again."));
      setValue("");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} noValidate className="space-y-4">
      <FormError message={error} />
      <Field id="mfa-code" label={recovery ? "Recovery code" : "Authentication code"}>
        <Input
          id="mfa-code"
          value={value}
          onChange={(e) => setValue(recovery ? e.target.value : e.target.value.replace(/\D/g, "").slice(0, 6))}
          inputMode={recovery ? "text" : "numeric"}
          autoComplete="one-time-code"
          autoFocus
          className={recovery ? undefined : "text-center font-mono text-lg tracking-[0.5em]"}
          maxLength={recovery ? 32 : 6}
        />
      </Field>
      <Button type="submit" size="lg" className="w-full" loading={busy}>
        {submitLabel}
      </Button>
      <div className="flex justify-between text-sm">
        {allowRecovery ? (
          <button type="button" onClick={() => { setRecovery((r) => !r); setValue(""); setError(null); }} className="font-medium text-emerald-800 underline-offset-4 hover:underline">
            {recovery ? "Use authenticator code" : "Use a recovery code"}
          </button>
        ) : <span />}
        {onCancel ? (
          <button type="button" onClick={onCancel} className="text-slate-600 underline-offset-4 hover:underline">
            Cancel
          </button>
        ) : null}
      </div>
    </form>
  );
}

// ------------------------------------------------------------------------------------------------ email verification
export function VerifyEmailForm() {
  const params = useSearchParams();
  const token = params.get("token") ?? "";
  const { refresh } = useSession();
  const [state, setState] = React.useState<"verifying" | "done" | "failed" | "idle">(token ? "verifying" : "idle");
  const [message, setMessage] = React.useState<string | null>(null);
  const ran = React.useRef(false);

  React.useEffect(() => {
    if (!token || ran.current) return;
    ran.current = true; // tokens are single-use: never submit twice (React strict mode re-runs effects)
    window.history.replaceState(null, "", "/verify-email");
    verifyEmail(token).then(
      () => { setState("done"); void refresh(); },
      (e) => { setState("failed"); setMessage(errorMessage(e, "This link is invalid or has expired.")); },
    );
  }, [token, refresh]);

  if (state === "verifying") return <AuthCard title="Verifying your email…"><p className="text-sm text-slate-600">One moment.</p></AuthCard>;
  if (state === "done")
    return (
      <AuthCard title="Email verified">
        <Alert tone="success" icon={<MailCheck aria-hidden />}>Your account is ready. You can now buy and download materials.</Alert>
        <Button asChild className="mt-6 w-full"><Link href="/materials">Browse materials</Link></Button>
      </AuthCard>
    );
  return (
    <AuthCard title={state === "failed" ? "Link expired" : "Verify your email"} description={message ?? "Enter your email and we'll send a new verification link."}>
      <ResendVerification />
    </AuthCard>
  );
}

export function ResendVerification({ email: initial = "" }: { email?: string }) {
  const [sent, setSent] = React.useState(false);
  const [busy, setBusy] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);
  async function onSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const email = String(new FormData(event.currentTarget).get("email") ?? "").trim();
    if (!EMAIL_RE.test(email)) return setError("Enter a valid email address.");
    setBusy(true);
    setError(null);
    try {
      await resendVerification(email);
      setSent(true);
    } catch (e) {
      setError(errorMessage(e, "We couldn't send the email. Please try again."));
    } finally {
      setBusy(false);
    }
  }
  if (sent) return <Alert tone="success" icon={<MailCheck aria-hidden />}>If the account needs verification, a new link is on its way. Check your inbox and spam folder.</Alert>;
  return (
    <form onSubmit={onSubmit} noValidate className="space-y-3">
      <FormError message={error} />
      <Field id="verify-email" label="Email address">
        <Input id="verify-email" name="email" type="email" autoComplete="email" defaultValue={initial} required />
      </Field>
      <Button type="submit" variant="outline" loading={busy}>Send verification link</Button>
    </form>
  );
}

// ------------------------------------------------------------------------------------------------ register
export function RegisterForm() {
  const router = useRouter();
  const params = useSearchParams();
  const next = safeNext(params.get("next"));
  const [errors, setErrors] = React.useState<Record<string, string>>({});
  const [formError, setFormError] = React.useState<string | null>(null);
  const [busy, setBusy] = React.useState(false);

  async function onSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const v = (k: string) => String(data.get(k) ?? "").trim();
    const found: Record<string, string> = {};
    if (!v("full_name")) found.full_name = "Enter your full name.";
    if (!EMAIL_RE.test(v("email"))) found.email = "Enter a valid email address.";
    if (v("phone") && !/^\+?[0-9 ]{10,15}$/.test(v("phone"))) found.phone = "Enter a valid phone number, e.g. 0803 000 0000.";
    if (String(data.get("password") ?? "").length < 10) found.password = "Use at least 10 characters.";
    if (!data.get("accept_terms")) found.accept_terms = "You need to accept the terms to create an account.";
    setErrors(found);
    if (Object.keys(found).length) return;

    setBusy(true);
    setFormError(null);
    try {
      await register({
        email: v("email"),
        password: String(data.get("password")),
        full_name: v("full_name"),
        phone: v("phone") || null,
        region: (v("region") || null) as Region | null,
        state_of_origin: v("state_of_origin") || null,
        accept_terms: true,
      });
      toast.success("Account created. Check your email for a verification link, then sign in.");
      router.push(`/login?next=${encodeURIComponent(next)}`);
    } catch (e) {
      setFormError(errorMessage(e, "We couldn't create your account. Please try again."));
      setBusy(false);
    }
  }

  return (
    <AuthCard
      title="Create your account"
      description={
        <>
          Already registered?{" "}
          <Link href="/login" className="font-medium text-emerald-800 underline-offset-4 hover:underline">
            Sign in
          </Link>
        </>
      }
    >
      <form onSubmit={onSubmit} noValidate className="space-y-4">
        <FormError message={formError} />
        <Field id="full_name" label="Full name" error={errors.full_name}>
          <Input id="full_name" name="full_name" autoComplete="name" required />
        </Field>
        <Field id="reg-email" label="Email address" error={errors.email}>
          <Input id="reg-email" name="email" type="email" autoComplete="email" required />
        </Field>
        <Field id="phone" label="Phone number (optional)" hint="For order support only. We never share it." error={errors.phone}>
          <Input id="phone" name="phone" type="tel" autoComplete="tel" inputMode="tel" />
        </Field>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field id="region" label="Region (optional)">
            <Select id="region" name="region" defaultValue="">
              <option value="">Prefer not to say</option>
              {REGIONS.map((r) => (
                <option key={r.code} value={r.code}>
                  {r.name}
                </option>
              ))}
            </Select>
          </Field>
          <Field id="state_of_origin" label="State (optional)">
            <Select id="state_of_origin" name="state_of_origin" defaultValue="">
              <option value="">Prefer not to say</option>
              {NIGERIAN_STATES.map((s) => (
                <option key={s.code} value={s.code}>
                  {s.name}
                </option>
              ))}
            </Select>
          </Field>
        </div>
        <Field id="reg-password" label="Password" hint="At least 10 characters." error={errors.password}>
          <PasswordInput id="reg-password" name="password" autoComplete="new-password" required />
        </Field>
        <div>
          <label className="flex items-start gap-2.5 text-sm text-slate-700">
            <input type="checkbox" name="accept_terms" className="mt-0.5 size-4 shrink-0 accent-emerald-700" aria-invalid={!!errors.accept_terms} aria-describedby={errors.accept_terms ? "terms-error" : undefined} />
            <span>
              I agree to the{" "}
              <Link href="/legal/terms" className="font-medium text-emerald-800 underline underline-offset-4">
                terms of use
              </Link>{" "}
              and{" "}
              <Link href="/legal/privacy" className="font-medium text-emerald-800 underline underline-offset-4">
                privacy policy
              </Link>
              .
            </span>
          </label>
          {errors.accept_terms ? (
            <p id="terms-error" className="mt-1.5 text-sm text-red-700">
              {errors.accept_terms}
            </p>
          ) : null}
        </div>
        <Button type="submit" size="lg" className="w-full" loading={busy}>
          Create account
        </Button>
      </form>
    </AuthCard>
  );
}

// ------------------------------------------------------------------------------------------------ password recovery
export function ForgotPasswordForm() {
  const [sent, setSent] = React.useState(false);
  const [busy, setBusy] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);

  async function onSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const email = String(new FormData(event.currentTarget).get("email") ?? "").trim();
    if (!EMAIL_RE.test(email)) {
      setError("Enter a valid email address.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await requestPasswordReset(email);
      setSent(true); // same message whether or not the account exists (no account enumeration)
    } catch (e) {
      setError(errorMessage(e, "We couldn't send the reset link. Please try again."));
    } finally {
      setBusy(false);
    }
  }

  if (sent) {
    return (
      <AuthCard title="Check your email">
        <Alert tone="success" icon={<MailCheck aria-hidden />}>
          If an account exists for that address, we've sent a link to reset your password. The link expires in 30 minutes.
        </Alert>
        <Button asChild variant="outline" className="mt-6 w-full">
          <Link href="/login">Back to sign in</Link>
        </Button>
      </AuthCard>
    );
  }

  return (
    <AuthCard title="Reset your password" description="Enter your account email and we'll send you a secure reset link.">
      <form onSubmit={onSubmit} noValidate className="space-y-4">
        <FormError message={error} />
        <Field id="forgot-email" label="Email address">
          <Input id="forgot-email" name="email" type="email" autoComplete="email" required />
        </Field>
        <Button type="submit" size="lg" className="w-full" loading={busy}>
          Send reset link
        </Button>
        <p className="text-center text-sm">
          <Link href="/login" className="font-medium text-emerald-800 underline-offset-4 hover:underline">
            Back to sign in
          </Link>
        </p>
      </form>
    </AuthCard>
  );
}

export function ResetPasswordForm() {
  const params = useSearchParams();
  const router = useRouter();
  const token = params.get("token") ?? "";
  const [error, setError] = React.useState<string | null>(null);
  const [busy, setBusy] = React.useState(false);

  // Remove the token from the address bar so it doesn't linger in history or get shared by accident.
  React.useEffect(() => {
    if (token) window.history.replaceState(null, "", "/reset-password");
  }, [token]);

  if (!token) {
    return (
      <AuthCard title="Reset link is invalid">
        <p className="text-sm text-slate-700">This link is missing or has expired. Request a new one to continue.</p>
        <Button asChild className="mt-6 w-full">
          <Link href="/forgot-password">Request a new link</Link>
        </Button>
      </AuthCard>
    );
  }

  async function onSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const password = String(data.get("password") ?? "");
    if (password.length < 10) return setError("Use at least 10 characters.");
    if (password !== data.get("confirm")) return setError("The passwords don't match.");
    setBusy(true);
    setError(null);
    try {
      await resetPassword(token, password);
      toast.success("Password updated. Please sign in.");
      router.replace("/login");
    } catch (e) {
      setError(errorMessage(e, "We couldn't reset your password. The link may have expired."));
      setBusy(false);
    }
  }

  return (
    <AuthCard title="Choose a new password" description="You'll be signed out of other devices.">
      <form onSubmit={onSubmit} noValidate className="space-y-4">
        <FormError message={error} />
        <Field id="new-password" label="New password" hint="At least 10 characters.">
          <PasswordInput id="new-password" name="password" autoComplete="new-password" required />
        </Field>
        <Field id="confirm-password" label="Confirm new password">
          <PasswordInput id="confirm-password" name="confirm" autoComplete="new-password" required />
        </Field>
        <Button type="submit" size="lg" className="w-full" loading={busy}>
          Update password
        </Button>
      </form>
    </AuthCard>
  );
}

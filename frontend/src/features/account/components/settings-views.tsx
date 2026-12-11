"use client";

import { Download, KeyRound, LifeBuoy, Monitor, ShieldCheck, Smartphone, Trash2 } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import * as React from "react";
import { toast } from "sonner";
import { EmptyState, ErrorState } from "@/components/shared";
import { Button } from "@/components/ui/button";
import { Alert, Badge, Card, Field, Input, Select, Skeleton, Textarea } from "@/components/ui/primitives";
import * as auth from "@/features/auth/api";
import { MfaCodeForm } from "@/features/auth/components/auth-forms";
import { useSession } from "@/features/auth/session-provider";
import { ApiError } from "@/lib/api/client";
import type { ConsentPurpose, MfaEnrollment, Region } from "@/lib/api/types";
import { NIGERIAN_STATES, REGIONS } from "@/lib/nigeria";
import { formatDate, formatDateTime } from "@/lib/utils";
import { SupportChannels } from "@/components/shared/support-channels";
import { whatsappLink } from "@/lib/support";
import { useAsync } from "../use-async";

const message = (e: unknown, fallback: string) => (e instanceof ApiError ? e.message : fallback);

function Section({ title, description, children }: { title: string; description?: string; children: React.ReactNode }) {
  return (
    <Card className="p-6">
      <h2 className="text-base font-semibold text-navy-950">{title}</h2>
      {description ? <p className="mt-1 text-sm text-slate-600">{description}</p> : null}
      <div className="mt-5">{children}</div>
    </Card>
  );
}

function Heading({ title, description }: { title: string; description: string }) {
  return (
    <div className="mb-6">
      <h1 className="text-2xl font-bold text-navy-950">{title}</h1>
      <p className="mt-1 text-sm text-slate-600">{description}</p>
    </div>
  );
}

// ------------------------------------------------------------------------------------------------ profile
export function ProfileView() {
  const { user, setUser } = useSession();
  const [busy, setBusy] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);
  if (!user) return null;

  async function onSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const d = new FormData(event.currentTarget);
    const v = (k: string) => String(d.get(k) ?? "").trim() || null;
    const phone = v("phone");
    if (phone && !/^\+?[0-9 ]{7,20}$/.test(phone)) return setError("Enter a valid phone number, e.g. 0803 000 0000.");
    setBusy(true);
    setError(null);
    try {
      setUser(await auth.updateProfile({ full_name: v("full_name"), phone, region: v("region") as Region | null, state_of_origin: v("state_of_origin") }));
      toast.success("Profile updated.");
    } catch (e) {
      setError(message(e, "We couldn't save your changes."));
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <Heading title="Profile" description="Your contact details. Region and state are optional." />
      <div className="space-y-6">
        <Section title="Personal details">
          <form onSubmit={onSubmit} noValidate className="grid max-w-xl gap-4">
            {error ? <Alert tone="danger" role="alert">{error}</Alert> : null}
            <Field id="p-email" label="Email address" hint="Contact support to change your sign-in email.">
              <Input id="p-email" value={user.email} disabled readOnly />
            </Field>
            <Field id="p-name" label="Full name">
              <Input id="p-name" name="full_name" defaultValue={user.full_name ?? ""} maxLength={200} autoComplete="name" />
            </Field>
            <Field id="p-phone" label="Phone number (optional)" hint="We text payment confirmations, refund updates and security alerts to this number. Never marketing.">
              <Input id="p-phone" name="phone" type="tel" defaultValue={user.phone ?? ""} maxLength={32} autoComplete="tel" />
            </Field>
            <div className="grid gap-4 sm:grid-cols-2">
              <Field id="p-region" label="Region (optional)">
                <Select id="p-region" name="region" defaultValue={user.region ?? ""}>
                  <option value="">Prefer not to say</option>
                  {REGIONS.map((r) => <option key={r.code} value={r.code}>{r.name}</option>)}
                </Select>
              </Field>
              <Field id="p-state" label="State (optional)">
                <Select id="p-state" name="state_of_origin" defaultValue={user.state_of_origin ?? ""}>
                  <option value="">Prefer not to say</option>
                  {NIGERIAN_STATES.map((s) => <option key={s.code} value={s.code}>{s.name}</option>)}
                </Select>
              </Field>
            </div>
            <div>
              <Button type="submit" loading={busy}>Save changes</Button>
            </div>
          </form>
        </Section>
        <p className="text-sm text-slate-600">
          Member since {formatDate(user.created_at)} ·{" "}
          {user.verified_at ? "Email verified" : <Link href="/verify-email" className="font-medium text-emerald-800 underline underline-offset-4">Verify your email</Link>}
        </p>
      </div>
    </>
  );
}

// ------------------------------------------------------------------------------------------------ security
export function SecurityView() {
  const { user, isStaff } = useSession();
  const params = useSearchParams();
  const enrollPrompt = params.get("enroll") === "1";
  const raw = params.get("next");
  // Same-site paths only (no open redirect); staff finish set-up in the admin console by default.
  const afterEnrol = raw && raw.startsWith("/") && !raw.startsWith("//") && !raw.startsWith("/\\") ? raw : isStaff ? "/admin" : null;
  return (
    <>
      <Heading title="Security" description="Password, two-step verification and signed-in devices." />
      <div className="space-y-6">
        {enrollPrompt && !user?.mfa_enabled ? (
          <Alert tone="warning" icon={<ShieldCheck aria-hidden />} title="One more step before the admin console">
            Staff accounts must turn on two-step verification before the admin console opens. It takes about a minute:
            set it up below, save your recovery codes, and you'll go straight to the admin console.
          </Alert>
        ) : null}
        <MfaSection required={isStaff && !user?.roles.includes("super_admin")} afterEnrol={afterEnrol} />
        <PasswordSection />
        <SessionsSection />
      </div>
    </>
  );
}

function PasswordSection() {
  const [busy, setBusy] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);
  async function onSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const d = new FormData(form);
    const current = String(d.get("current") ?? "");
    const next = String(d.get("next") ?? "");
    if (!current) return setError("Enter your current password.");
    if (next.length < 10) return setError("Your new password needs at least 10 characters.");
    if (next !== d.get("confirm")) return setError("The new passwords don't match.");
    setBusy(true);
    setError(null);
    try {
      const res = await auth.changePassword(current, next);
      toast.success(res.message);
      form.reset();
    } catch (e) {
      setError(message(e, "We couldn't change your password."));
    } finally {
      setBusy(false);
    }
  }
  return (
    <Section title="Password" description="Changing your password signs you out on other devices.">
      <form onSubmit={onSubmit} noValidate className="grid max-w-md gap-4">
        {error ? <Alert tone="danger" role="alert">{error}</Alert> : null}
        <Field id="pw-current" label="Current password"><Input id="pw-current" name="current" type="password" autoComplete="current-password" /></Field>
        <Field id="pw-new" label="New password" hint="At least 10 characters."><Input id="pw-new" name="next" type="password" autoComplete="new-password" /></Field>
        <Field id="pw-confirm" label="Confirm new password"><Input id="pw-confirm" name="confirm" type="password" autoComplete="new-password" /></Field>
        <div><Button type="submit" variant="navy" loading={busy}><KeyRound /> Change password</Button></div>
      </form>
    </Section>
  );
}

function MfaSection({ required, afterEnrol }: { required: boolean; afterEnrol: string | null }) {
  const { user, setUser } = useSession();
  const router = useRouter();
  const [enrollment, setEnrollment] = React.useState<MfaEnrollment | null>(null);
  const [codes, setCodes] = React.useState<string[] | null>(null);
  const [busy, setBusy] = React.useState(false);

  async function start() {
    setBusy(true);
    try {
      setEnrollment(await auth.enrollMfa());
    } catch (e) {
      toast.error(message(e, "We couldn't start set-up."));
    } finally {
      setBusy(false);
    }
  }

  if (codes) {
    return (
      <Section title="Save your recovery codes" description="Each code works once if you lose your phone. Store them somewhere safe — they won't be shown again.">
        <ul className="grid max-w-md grid-cols-2 gap-2 rounded-lg border border-border bg-slate-50 p-4 font-mono text-sm">
          {codes.map((c) => <li key={c}>{c}</li>)}
        </ul>
        <div className="mt-4 flex gap-2">
          <Button variant="outline" onClick={() => { void navigator.clipboard?.writeText(codes.join("\n")); toast.success("Copied."); }}>Copy codes</Button>
          <Button onClick={() => (afterEnrol ? router.replace(afterEnrol) : setCodes(null))}>
            {afterEnrol === "/admin" ? "I've saved them — open the admin console" : "I've saved them"}
          </Button>
        </div>
      </Section>
    );
  }

  if (user?.mfa_enabled) {
    return (
      <Section title="Two-step verification">
        <div className="flex items-center gap-3">
          <Badge tone="success"><ShieldCheck className="size-3.5" aria-hidden /> On</Badge>
          <p className="text-sm text-slate-700">You'll enter a code from your authenticator app when you sign in.</p>
        </div>
        {required ? <p className="mt-3 text-sm text-slate-600">Required for staff accounts. To reset it, contact an administrator.</p> : null}
        {required && afterEnrol ? (
          <Button className="mt-4" onClick={() => router.replace(afterEnrol)}>Go to the admin console</Button>
        ) : null}
      </Section>
    );
  }

  return (
    <Section
      title="Two-step verification"
      description={required ? "Required for staff accounts." : "Add a second step at sign-in using an authenticator app such as Google Authenticator or Microsoft Authenticator."}
    >
      {!enrollment ? (
        <Button onClick={start} loading={busy}><Smartphone /> Set up two-step verification</Button>
      ) : (
        <div className="grid max-w-md gap-5">
          <ol className="list-decimal space-y-2 pl-5 text-sm text-slate-700">
            <li>
              Open an authenticator app (Google Authenticator, Microsoft Authenticator or similar) and add an account.
              On this phone,{" "}
              <a href={enrollment.otpauth_uri} className="font-medium text-emerald-800 underline underline-offset-4">tap here to add it</a>.
              On a computer, choose <strong>Enter a setup key</strong> in the app, give it any name (e.g. PrepZendra) and
              type this key — time-based:
            </li>
          </ol>
          <p className="break-all rounded-md border border-border bg-slate-50 px-3 py-2 font-mono text-sm tracking-wider text-navy-950">{enrollment.secret}</p>
          <p className="text-sm text-slate-700">2. Enter the 6-digit code it shows.</p>
          <MfaCodeForm
            allowRecovery={false}
            submitLabel="Turn on"
            onCancel={() => setEnrollment(null)}
            onSubmit={async ({ code }) => {
              const res = await auth.confirmMfa(code!);
              if (user) setUser({ ...user, mfa_enabled: true });
              setEnrollment(null);
              setCodes(res.recovery_codes);
            }}
          />
        </div>
      )}
    </Section>
  );
}

function SessionsSection() {
  const sessions = useAsync(auth.listSessions);
  const [busy, setBusy] = React.useState<string | null>(null);

  async function revoke(id: string | "others") {
    setBusy(id);
    try {
      if (id === "others") await auth.revokeOtherSessions();
      else await auth.revokeSession(id);
      toast.success(id === "others" ? "Signed out of other devices." : "Device signed out.");
      sessions.retry();
    } catch (e) {
      toast.error(message(e, "We couldn't sign that device out."));
    } finally {
      setBusy(null);
    }
  }

  return (
    <Section title="Where you're signed in" description="Sign out any device you don't recognise, then change your password.">
      {sessions.loading ? (
        <Skeleton className="h-24 w-full" />
      ) : sessions.error ? (
        <ErrorState title="Couldn't load devices" description="Please try again." action={<Button variant="outline" onClick={sessions.retry}>Retry</Button>} />
      ) : (
        <>
          <ul className="divide-y divide-border rounded-lg border border-border">
            {sessions.data?.map((s) => (
              <li key={s.id} className="flex flex-col gap-2 p-4 sm:flex-row sm:items-center">
                <Monitor className="size-5 shrink-0 text-navy-700" aria-hidden />
                <div className="min-w-0 flex-1 text-sm">
                  <p className="truncate font-medium text-navy-950">{describeAgent(s.user_agent)} {s.current ? <Badge tone="success" className="ml-1">This device</Badge> : null}</p>
                  <p className="text-slate-600">{s.ip_address ?? "Unknown IP"} · Last active {formatDateTime(s.last_seen_at)}</p>
                </div>
                {!s.current ? (
                  <Button size="sm" variant="outline" loading={busy === s.id} onClick={() => revoke(s.id)}>Sign out</Button>
                ) : null}
              </li>
            ))}
          </ul>
          {(sessions.data?.length ?? 0) > 1 ? (
            <Button className="mt-4" variant="outline" loading={busy === "others"} onClick={() => revoke("others")}>Sign out of all other devices</Button>
          ) : null}
        </>
      )}
    </Section>
  );
}

function describeAgent(ua: string | null): string {
  if (!ua) return "Unknown device";
  const os = /Android/i.test(ua) ? "Android" : /iPhone|iPad/i.test(ua) ? "iOS" : /Mac OS/i.test(ua) ? "macOS" : /Windows/i.test(ua) ? "Windows" : /Linux/i.test(ua) ? "Linux" : "Device";
  const browser = /Edg\//.test(ua) ? "Edge" : /Chrome\//.test(ua) ? "Chrome" : /Firefox\//.test(ua) ? "Firefox" : /Safari\//.test(ua) ? "Safari" : "Browser";
  return `${browser} on ${os}`;
}

// ------------------------------------------------------------------------------------------------ privacy (NDPA rights)
const CONSENTS: { purpose: ConsentPurpose; label: string; description: string; locked?: boolean }[] = [
  { purpose: "terms_and_privacy", label: "Terms and privacy policy", description: "Required to use your account.", locked: true },
  { purpose: "marketing_email", label: "Product news by email", description: "New packs and updates for exams you follow. No spam; unsubscribe any time." },
  { purpose: "analytics", label: "Usage analytics", description: "Anonymous usage statistics that help us improve the site." },
];

export function PrivacyView() {
  const consents = useAsync(auth.getConsents);
  const [saving, setSaving] = React.useState<ConsentPurpose | null>(null);
  const [exporting, setExporting] = React.useState(false);

  async function toggle(purpose: ConsentPurpose, granted: boolean) {
    setSaving(purpose);
    try {
      consents.setData(await auth.setConsent(purpose, granted));
      toast.success("Preference saved.");
    } catch (e) {
      toast.error(message(e, "We couldn't save that preference."));
    } finally {
      setSaving(null);
    }
  }

  async function download() {
    setExporting(true);
    try {
      const data = await auth.exportMyData();
      const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }));
      const a = Object.assign(document.createElement("a"), { href: url, download: `prepzentra-data-${new Date().toISOString().slice(0, 10)}.json` });
      a.click();
      setTimeout(() => URL.revokeObjectURL(url), 5000);
    } catch (e) {
      toast.error(message(e, "We couldn't prepare your data."));
    } finally {
      setExporting(false);
    }
  }

  return (
    <>
      <Heading title="Privacy & data" description="Your choices and your rights under the Nigeria Data Protection Act 2023." />
      <div className="space-y-6">
        <Section title="Communication & consent">
          {consents.loading ? <Skeleton className="h-32 w-full" /> : (
            <ul className="divide-y divide-border">
              {CONSENTS.map((c) => {
                const on = !!consents.data?.[c.purpose];
                return (
                  <li key={c.purpose} className="flex items-start justify-between gap-4 py-3">
                    <div>
                      <p className="text-sm font-medium text-navy-950" id={`consent-${c.purpose}`}>{c.label}</p>
                      <p className="text-sm text-slate-600">{c.description}</p>
                    </div>
                    <button
                      type="button"
                      role="switch"
                      aria-checked={on}
                      aria-labelledby={`consent-${c.purpose}`}
                      disabled={c.locked || saving === c.purpose}
                      onClick={() => toggle(c.purpose, !on)}
                      className={`relative mt-0.5 inline-flex h-6 w-11 shrink-0 items-center rounded-full transition-colors disabled:cursor-not-allowed disabled:opacity-60 ${on ? "bg-emerald-700" : "bg-slate-300"}`}
                    >
                      <span className={`inline-block size-5 rounded-full bg-white shadow transition-transform ${on ? "translate-x-5.5" : "translate-x-0.5"}`} />
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
        </Section>
        <Section title="Download your data" description="A copy of your profile, orders, payments, receipts, materials, consents and support requests (JSON).">
          <Button variant="outline" onClick={download} loading={exporting}><Download /> Download my data</Button>
        </Section>
        <DeletionSection />
      </div>
    </>
  );
}

function DeletionSection() {
  const [confirming, setConfirming] = React.useState(false);
  const [busy, setBusy] = React.useState(false);
  const [done, setDone] = React.useState<string | null>(null);

  async function onSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const d = new FormData(event.currentTarget);
    if (!d.get("confirm")) return toast.error("Tick the box to confirm.");
    setBusy(true);
    try {
      const ticket = await auth.requestDeletion(String(d.get("reason") ?? "").trim().slice(0, 1000) || null);
      setDone(ticket.id);
    } catch (e) {
      toast.error(message(e, "We couldn't submit your request."));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Section title="Delete my account" description="We'll erase your personal data. Records we must keep by law (such as payment receipts) are retained in anonymised form.">
      {done ? (
        <Alert tone="success">Request received (reference {done.slice(0, 8).toUpperCase()}). Our team will confirm by email before anything is deleted.</Alert>
      ) : !confirming ? (
        <Button variant="destructive" onClick={() => setConfirming(true)}><Trash2 /> Request account deletion</Button>
      ) : (
        <form onSubmit={onSubmit} className="grid max-w-lg gap-4">
          <Alert tone="warning">You'll lose access to all purchased materials. This can't be undone once processed.</Alert>
          <Field id="del-reason" label="Reason (optional)"><Textarea id="del-reason" name="reason" rows={3} maxLength={1000} /></Field>
          <label className="flex items-start gap-2.5 text-sm text-slate-700">
            <input type="checkbox" name="confirm" className="mt-0.5 size-4 accent-emerald-700" /> I understand and want to delete my account.
          </label>
          <div className="flex gap-2">
            <Button type="submit" variant="destructive" loading={busy}>Submit request</Button>
            <Button type="button" variant="ghost" onClick={() => setConfirming(false)}>Cancel</Button>
          </div>
        </form>
      )}
    </Section>
  );
}

// ------------------------------------------------------------------------------------------------ support history
const TICKET_TONE: Record<string, "warning" | "navy" | "success" | "neutral"> = { OPEN: "warning", IN_PROGRESS: "navy", RESOLVED: "success", CLOSED: "neutral" };

export function SupportHistoryView() {
  const tickets = useAsync(auth.mySupportRequests);
  return (
    <>
      <div className="mb-6 flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h1 className="text-2xl font-bold text-navy-950">Support requests</h1>
          <p className="mt-1 text-sm text-slate-600">Messages you've sent us and their status.</p>
        </div>
        <Button asChild><Link href="/contact">New request</Link></Button>
      </div>
      {tickets.loading ? (
        <Skeleton className="h-40 w-full" />
      ) : tickets.error ? (
        <ErrorState title="Couldn't load your requests" description="Please try again." action={<Button variant="outline" onClick={tickets.retry}>Retry</Button>} />
      ) : tickets.data?.length ? (
        <ul className="space-y-3">
          {tickets.data.map((t) => (
            <li key={t.id}>
              <Card className="flex flex-col gap-2 p-4 sm:flex-row sm:items-center">
                <div className="min-w-0 flex-1">
                  <p className="font-medium text-navy-950">{t.subject}</p>
                  <p className="text-sm text-slate-600">
                    <span className="font-mono">{t.id.slice(0, 8).toUpperCase()}</span> · {t.category.replace("_", " ")} · {formatDateTime(t.created_at)}
                  </p>
                </div>
                <Badge tone={TICKET_TONE[t.status] ?? "neutral"}>{t.status.replace("_", " ").toLowerCase().replace(/^\w/, (c) => c.toUpperCase())}</Badge>
                {t.status !== "CLOSED" ? (
                  <a
                    href={whatsappLink(`request ${t.id.slice(0, 8).toUpperCase()} (${t.subject})`)}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="text-sm font-medium text-emerald-800 underline-offset-4 hover:underline sm:ml-3"
                  >
                    Follow up on WhatsApp
                  </a>
                ) : null}
              </Card>
            </li>
          ))}
        </ul>
      ) : (
        <EmptyState icon={LifeBuoy} title="No support requests" description="If something goes wrong with a payment or download, we're here to help." />
      )}
      <Card className="mt-8 p-5">
        <h2 className="text-base font-semibold text-navy-950">Need help right now?</h2>
        <p className="mt-1 text-sm text-slate-600">Chat with us on WhatsApp, call, send an SMS or email the support team.</p>
        <div className="mt-4">
          <SupportChannels />
        </div>
      </Card>
    </>
  );
}

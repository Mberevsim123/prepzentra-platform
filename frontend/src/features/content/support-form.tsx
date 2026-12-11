"use client";

import { CircleAlert, CircleCheck, LogIn } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import * as React from "react";
import { Button } from "@/components/ui/button";
import { Alert, Card, Field, Input, Select, Skeleton, Textarea } from "@/components/ui/primitives";
import { submitSupportRequest } from "@/features/auth/api";
import { useSession } from "@/features/auth/session-provider";
import { ApiError } from "@/lib/api/client";
import type { SupportRequestInput } from "@/lib/api/types";

const TOPICS: { value: SupportRequestInput["category"]; label: string }[] = [
  { value: "payment", label: "Payment or order" },
  { value: "download", label: "Downloading my material" },
  { value: "account", label: "My account" },
  { value: "data_request", label: "My personal data" },
  { value: "general", label: "Something else" },
];

export function SupportForm() {
  const { status } = useSession();
  const params = useSearchParams();
  const topic = TOPICS.some((t) => t.value === params.get("topic")) ? (params.get("topic") as SupportRequestInput["category"]) : "general";
  const orderRef = (params.get("order") ?? "").slice(0, 40);
  const [errors, setErrors] = React.useState<Record<string, string>>({});
  const [formError, setFormError] = React.useState<string | null>(null);
  const [busy, setBusy] = React.useState(false);
  const [ticket, setTicket] = React.useState<string | null>(null);

  if (status === "loading") return <Skeleton className="h-96 w-full" />;

  if (status === "anonymous") {
    return (
      <Card className="p-6">
        <h2 className="text-lg font-semibold text-navy-950">Send us a message</h2>
        <p className="mt-2 text-sm leading-relaxed text-slate-700">
          Sign in so we can see your orders and resolve payment or download issues faster. Not registered? Email or WhatsApp us
          using the details on this page.
        </p>
        <Button asChild className="mt-5">
          <Link href="/login?next=/contact">
            <LogIn /> Sign in to continue
          </Link>
        </Button>
      </Card>
    );
  }

  if (ticket) {
    return (
      <Card className="p-6">
        <Alert tone="success" icon={<CircleCheck aria-hidden />} title="Message received">
          Your reference is <span className="font-mono font-medium">{ticket.slice(0, 8).toUpperCase()}</span>. We'll reply to your
          account email. For payment issues, please don't pay again while we check.
        </Alert>
        <Button variant="outline" className="mt-5" onClick={() => setTicket(null)}>
          Send another message
        </Button>
      </Card>
    );
  }

  async function onSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const subject = String(data.get("subject") ?? "").trim();
    const message = String(data.get("message") ?? "").trim();
    const found: Record<string, string> = {};
    if (subject.length < 3) found.subject = "Add a short subject (at least 3 characters).";
    if (message.length < 10) found.message = "Tell us a little more (at least 10 characters).";
    setErrors(found);
    if (Object.keys(found).length) return;
    setBusy(true);
    setFormError(null);
    try {
      const { id } = await submitSupportRequest({
        category: data.get("category") as SupportRequestInput["category"],
        subject: subject.slice(0, 200),
        message: message.slice(0, 5000),
      });
      setTicket(id);
    } catch (e) {
      setFormError(e instanceof ApiError ? e.message : "We couldn't send your message. Please try again or email us.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card className="p-6">
      <h2 className="text-lg font-semibold text-navy-950">Send us a message</h2>
      <form onSubmit={onSubmit} noValidate className="mt-5 space-y-4">
        {formError ? (
          <Alert tone="danger" icon={<CircleAlert aria-hidden />} role="alert">
            {formError}
          </Alert>
        ) : null}
        <Field id="category" label="What do you need help with?">
          <Select id="category" name="category" defaultValue={topic}>
            {TOPICS.map((t) => (
              <option key={t.value} value={t.value}>
                {t.label}
              </option>
            ))}
          </Select>
        </Field>
        <Field id="subject" label="Subject" error={errors.subject}>
          <Input id="subject" name="subject" maxLength={200} defaultValue={orderRef ? `Order ${orderRef}` : ""} required />
        </Field>
        <Field id="message" label="Message" hint="Include your order or payment reference if you have one." error={errors.message}>
          <Textarea id="message" name="message" rows={6} maxLength={5000} required />
        </Field>
        <Button type="submit" loading={busy}>
          Send message
        </Button>
      </form>
    </Card>
  );
}

"use client";

import { MailWarning } from "lucide-react";
import { Alert } from "@/components/ui/primitives";
import { ResendVerification } from "@/features/auth/components/auth-forms";
import { useSession } from "@/features/auth/session-provider";

/** Shown while the email is unverified: the backend refuses checkout and downloads until it is verified. */
export function VerificationBanner() {
  const { user } = useSession();
  if (!user || user.verified_at) return null;
  return (
    <Alert tone="warning" icon={<MailWarning aria-hidden />} title="Verify your email to buy and download materials" className="mb-6">
      <p>We sent a link to {user.email}. Didn't get it?</p>
      <div className="mt-3 max-w-sm">
        <ResendVerification email={user.email} />
      </div>
    </Alert>
  );
}

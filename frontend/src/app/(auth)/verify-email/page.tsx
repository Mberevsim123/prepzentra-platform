import type { Metadata } from "next";
import { Suspense } from "react";
import { Skeleton } from "@/components/ui/primitives";
import { VerifyEmailForm } from "@/features/auth/components/auth-forms";

export const metadata: Metadata = { title: "Verify your email", robots: { index: false } };

export default function Page() {
  return (
    <Suspense fallback={<Skeleton className="h-96 w-full" />}>
      <VerifyEmailForm />
    </Suspense>
  );
}

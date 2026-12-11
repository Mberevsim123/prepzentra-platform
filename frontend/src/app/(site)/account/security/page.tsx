import type { Metadata } from "next";
import { Suspense } from "react";
import { Skeleton } from "@/components/ui/primitives";
import { SecurityView } from "@/features/account/components/settings-views";

export const metadata: Metadata = { title: "Security" };

export default function Page() {
  return (
    <Suspense fallback={<Skeleton className="h-96 w-full" />}>
      <SecurityView />
    </Suspense>
  );
}

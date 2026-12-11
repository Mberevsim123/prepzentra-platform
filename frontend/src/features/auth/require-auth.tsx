"use client";

import { usePathname, useRouter } from "next/navigation";
import * as React from "react";
import { Skeleton } from "@/components/ui/primitives";
import { useSession } from "./session-provider";

/**
 * Client-side gate for signed-in areas. This is a UX convenience only: the backend enforces authentication and
 * roles on every request, so nothing sensitive is protected by this component alone.
 */
export function RequireAuth({ children }: { children: React.ReactNode }) {
  const { status } = useSession();
  const router = useRouter();
  const pathname = usePathname();

  React.useEffect(() => {
    if (status === "anonymous") router.replace(`/login?next=${encodeURIComponent(pathname)}`);
  }, [status, router, pathname]);

  if (status !== "authenticated") {
    return (
      <div className="space-y-4" aria-busy="true" aria-label="Loading">
        <Skeleton className="h-8 w-64" />
        <Skeleton className="h-32 w-full" />
        <Skeleton className="h-32 w-full" />
      </div>
    );
  }
  return <>{children}</>;
}

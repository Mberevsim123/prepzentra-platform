import type { Metadata } from "next";
import { Container } from "@/components/ui/primitives";
import { RequireAuth } from "@/features/auth/require-auth";
import { AccountNav } from "@/features/account/components/account-nav";
import { VerificationBanner } from "@/features/account/components/verification-banner";

export const metadata: Metadata = { title: { default: "My account", template: "%s · My account · PrepZentra" }, robots: { index: false } };

export default function AccountLayout({ children }: { children: React.ReactNode }) {
  return (
    <Container className="py-8 lg:py-10">
      <div className="grid gap-8 lg:grid-cols-[14rem_1fr]">
        <div className="min-w-0">
          <AccountNav />
        </div>
        <div className="min-w-0">
          <RequireAuth>
            <VerificationBanner />
            {children}
          </RequireAuth>
        </div>
      </div>
    </Container>
  );
}

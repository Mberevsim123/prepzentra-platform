import type { Metadata } from "next";
import { ProfileView } from "@/features/account/components/settings-views";

export const metadata: Metadata = { title: "Profile" };

export default function Page() {
  return <ProfileView />;
}

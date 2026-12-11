import type { Metadata } from "next";
import { UsersSection } from "@/features/admin/sections/people";

export const metadata: Metadata = { title: "Users" };

export default function Page() {
  return <UsersSection />;
}

import type { Metadata } from "next";
import { LoginForm } from "@/features/auth/components/auth-forms";

export const metadata: Metadata = { title: "Sign in", robots: { index: false } };

/** Reading the address on the server sends the finished form in the first response instead of an empty box. */
export default async function Page({ searchParams }: { searchParams: Promise<Record<string, string | string[] | undefined>> }) {
  await searchParams;
  return <LoginForm />;
}

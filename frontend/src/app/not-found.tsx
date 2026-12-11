import { SearchX } from "lucide-react";
import Link from "next/link";
import { Logo } from "@/components/shared";
import { Button } from "@/components/ui/button";

export default function NotFound() {
  return (
    <main id="main" className="flex min-h-dvh flex-col items-center justify-center bg-slate-50 px-4 text-center">
      <Link href="/" aria-label="PrepZentra home">
        <Logo />
      </Link>
      <SearchX className="mt-10 size-10 text-navy-700" aria-hidden />
      <h1 className="mt-4 text-2xl font-bold text-navy-950">We couldn't find that page</h1>
      <p className="mt-2 max-w-md text-slate-600">It may have moved, or the link may be mistyped. Try searching the materials instead.</p>
      <div className="mt-8 flex flex-col gap-3 sm:flex-row">
        <Button asChild>
          <Link href="/materials">Browse materials</Link>
        </Button>
        <Button asChild variant="outline">
          <Link href="/">Go to homepage</Link>
        </Button>
      </div>
    </main>
  );
}

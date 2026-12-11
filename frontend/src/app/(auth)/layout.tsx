import Link from "next/link";
import { Logo } from "@/components/shared";

export default function AuthLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex min-h-dvh flex-col bg-slate-50">
      <header className="border-b border-border bg-white">
        <div className="mx-auto flex h-16 max-w-7xl items-center justify-between px-4 sm:px-6 lg:px-8">
          <Link href="/" aria-label="PrepZentra home">
            <Logo />
          </Link>
          <Link href="/materials" className="text-sm font-medium text-slate-700 hover:text-navy-950">
            Browse materials
          </Link>
        </div>
      </header>
      <main id="main" className="flex flex-1 items-start justify-center px-4 py-10 sm:py-16">
        <div className="w-full max-w-md">{children}</div>
      </main>
      <footer className="py-6 text-center text-xs text-slate-600">
        <Link href="/legal/terms" className="hover:underline">
          Terms
        </Link>
        <span className="mx-2" aria-hidden>
          ·
        </span>
        <Link href="/legal/privacy" className="hover:underline">
          Privacy
        </Link>
        <span className="mx-2" aria-hidden>
          ·
        </span>
        <Link href="/contact" className="hover:underline">
          Help
        </Link>
      </footer>
    </div>
  );
}

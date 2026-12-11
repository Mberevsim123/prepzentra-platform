import { permanentRedirect } from "next/navigation";

type SP = Record<string, string | string[] | undefined>;

/** Recruitment updates now live in the Blog; old /jobs links keep working (with their filters). */
export default async function JobsPage({ searchParams }: { searchParams: Promise<SP> }) {
  const sp = await searchParams;
  const qs = new URLSearchParams();
  for (const [k, v] of Object.entries(sp)) {
    const value = Array.isArray(v) ? v[0] : v;
    if (value) qs.set(k, value);
  }
  permanentRedirect(qs.size ? `/blog?${qs}` : "/blog");
}

import { Container, Skeleton } from "@/components/ui/primitives";

export default function Loading() {
  return (
    <Container className="py-8" aria-busy>
      <span className="sr-only">Loading material…</span>
      <Skeleton className="h-4 w-64" />
      <div className="mt-6 grid gap-10 lg:grid-cols-[1fr_24rem]">
        <div className="space-y-4">
          <Skeleton className="h-6 w-28" />
          <Skeleton className="h-9 w-full max-w-2xl" />
          <Skeleton className="h-5 w-full max-w-xl" />
          <div className="grid gap-3 pt-8 sm:grid-cols-2">
            <Skeleton className="h-40" />
            <Skeleton className="h-40" />
          </div>
        </div>
        <div className="space-y-4">
          <Skeleton className="aspect-[4/3]" />
          <Skeleton className="h-72" />
        </div>
      </div>
    </Container>
  );
}

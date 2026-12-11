import { cva, type VariantProps } from "class-variance-authority";
import { Loader2 } from "lucide-react";
import { Slot } from "radix-ui";
import * as React from "react";
import { cn } from "@/lib/utils";

export const buttonVariants = cva(
  "inline-flex items-center justify-center gap-2 whitespace-nowrap rounded-md text-sm font-semibold transition-colors disabled:pointer-events-none disabled:opacity-60 [&_svg]:size-4 [&_svg]:shrink-0",
  {
    variants: {
      variant: {
        // Amber CTA with navy text (11:1). The inset ring gives the edge enough contrast on white pages.
        // Theme-aware: sunrise amber with navy text on the public site, primary blue with white text in the admin.
        primary:
          "bg-cta text-cta-fg shadow-sm ring-1 ring-inset ring-cta-ring/60 hover:bg-cta-hover active:bg-cta-active",
        success: "bg-emerald-700 text-white hover:bg-emerald-800 active:bg-emerald-900",
        navy: "bg-navy-900 text-white hover:bg-navy-800 active:bg-navy-950",
        outline: "border border-slate-300 bg-white text-navy-900 hover:bg-slate-50 hover:border-slate-400",
        ghost: "text-navy-900 hover:bg-slate-100",
        link: "text-emerald-800 underline-offset-4 hover:underline px-0 h-auto",
        destructive: "bg-red-700 text-white hover:bg-red-800",
      },
      size: {
        sm: "h-9 px-3",
        md: "h-11 px-4", // 44px: comfortable touch target (WCAG 2.5.8 needs ≥24px)
        lg: "h-12 px-6 text-base",
        icon: "size-11",
      },
    },
    defaultVariants: { variant: "primary", size: "md" },
  },
);

export interface ButtonProps
  extends React.ButtonHTMLAttributes<HTMLButtonElement>,
    VariantProps<typeof buttonVariants> {
  asChild?: boolean;
  loading?: boolean;
}

export function Button({ className, variant, size, asChild, loading, disabled, children, ...props }: ButtonProps) {
  const Comp = asChild ? Slot.Root : "button";
  return (
    <Comp
      className={cn(buttonVariants({ variant, size }), className)}
      disabled={asChild ? undefined : disabled || loading}
      aria-busy={loading || undefined}
      {...props}
    >
      {asChild ? (
        children
      ) : (
        <>
          {loading ? <Loader2 className="animate-spin" aria-hidden /> : null}
          {children}
        </>
      )}
    </Comp>
  );
}

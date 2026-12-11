import { Lock } from "lucide-react";
import { Card, Separator } from "@/components/ui/primitives";
import { formatNaira } from "@/lib/utils";

/** Presentational totals. Figures always come from the server's cart/order response, never computed here. */
export function OrderSummary({
  subtotalKobo,
  discountKobo,
  totalKobo,
  children,
  title = "Order summary",
}: {
  subtotalKobo: number;
  discountKobo: number;
  totalKobo: number;
  children?: React.ReactNode;
  title?: string;
}) {
  return (
    <Card className="p-5">
      <h2 className="text-base font-semibold text-navy-950">{title}</h2>
      <dl className="mt-4 space-y-2 text-sm">
        <div className="flex justify-between">
          <dt className="text-slate-600">Subtotal</dt>
          <dd className="tabular-nums text-navy-950">{formatNaira(subtotalKobo, { exact: true })}</dd>
        </div>
        {discountKobo > 0 ? (
          <div className="flex justify-between">
            <dt className="text-slate-600">Discount</dt>
            <dd className="tabular-nums text-emerald-800">−{formatNaira(discountKobo, { exact: true })}</dd>
          </div>
        ) : null}
        <Separator className="my-3" />
        <div className="flex justify-between text-base">
          <dt className="font-semibold text-navy-950">Total</dt>
          <dd className="font-bold tabular-nums text-navy-950">{formatNaira(totalKobo, { exact: true })}</dd>
        </div>
      </dl>
      {children ? <div className="mt-5">{children}</div> : null}
      <p className="mt-4 flex items-start gap-2 text-xs leading-relaxed text-slate-600">
        <Lock className="mt-0.5 size-3.5 shrink-0" aria-hidden />
        Payments are processed securely by Paystack. PrepZentra never sees or stores your card details.
      </p>
    </Card>
  );
}

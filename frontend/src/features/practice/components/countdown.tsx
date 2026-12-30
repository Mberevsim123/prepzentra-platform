"use client";

import { Timer } from "lucide-react";
import * as React from "react";
import { cn } from "@/lib/utils";

const clock = (s: number) => {
  const h = Math.floor(s / 3600);
  const mm = String(Math.floor((s % 3600) / 60)).padStart(2, "0");
  return `${h ? `${h}:` : ""}${mm}:${String(s % 60).padStart(2, "0")}`;
};

/**
 * Shows the time left by the server's clock: `serverTime` gives the difference from this device. The server closes
 * the mock itself; `onEnd` only asks for the result.
 */
export function Countdown({ deadline, serverTime, onEnd }: { deadline: string; serverTime: string; onEnd: () => void }) {
  const skew = React.useMemo(() => new Date(serverTime).getTime() - Date.now(), [serverTime]);
  const left = React.useCallback(() => Math.max(0, Math.ceil((new Date(deadline).getTime() - Date.now() - skew) / 1000)), [deadline, skew]);
  const [seconds, setSeconds] = React.useState(left);
  const end = React.useRef(onEnd);
  end.current = onEnd;

  React.useEffect(() => {
    let timer = 0;
    const tick = () => {
      const s = left();
      setSeconds(s);
      if (s > 0) timer = window.setTimeout(tick, 500);
      else end.current();
    };
    tick();
    return () => window.clearTimeout(timer);
  }, [left]);

  const warning = seconds <= 60 ? "Less than one minute left" : seconds <= 300 ? "Less than five minutes left" : "";
  return (
    <div className={cn("flex items-center gap-2 rounded-md px-3 py-1.5 font-semibold tabular-nums", seconds <= 60 ? "bg-red-50 text-red-800" : seconds <= 300 ? "bg-amber-50 text-amber-800" : "bg-slate-100 text-navy-950")}>
      <Timer className="size-4" aria-hidden />
      <span role="timer" aria-label="Time left">{clock(seconds)}</span>
      <span className="sr-only" role="status">{warning}</span>
    </div>
  );
}

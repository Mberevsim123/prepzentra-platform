"use client";

import * as React from "react";

export interface SlideLogo {
  src: string;
  name: string;
}

/**
 * One logo at a time, filling the panel, sliding left to the next in an endless loop. A copy of the first logo is
 * appended so the loop wraps without a visible jump back. Pauses on hover or keyboard focus and while the tab is
 * hidden; with reduced motion the logos change in place without sliding.
 */
export function LogoSlider({
  logos,
  interval = 3200,
  delay = 0,
  className,
}: {
  logos: SlideLogo[];
  interval?: number;
  /** Start offset in ms, so neighbouring panels do not all move at the same moment. */
  delay?: number;
  className?: string;
}) {
  const [index, setIndex] = React.useState(0);
  const [animate, setAnimate] = React.useState(true);
  const [paused, setPaused] = React.useState(false);
  const reduced = React.useSyncExternalStore(
    (cb) => {
      const m = window.matchMedia("(prefers-reduced-motion: reduce)");
      m.addEventListener("change", cb);
      return () => m.removeEventListener("change", cb);
    },
    () => window.matchMedia("(prefers-reduced-motion: reduce)").matches,
    () => false,
  );
  const count = logos.length;
  // Only the logo on show and the next one are downloaded; the rest follow as the panel moves.
  const [reached, setReached] = React.useState(0);
  if (index > reached) setReached(index);

  React.useEffect(() => {
    if (count < 2 || paused) return;
    let timer: number | undefined;
    const tick = () => {
      if (document.visibilityState === "visible") {
        setAnimate(!reduced);
        setIndex((i) => (reduced ? (i + 1) % count : i + 1));
      }
      timer = window.setTimeout(tick, interval);
    };
    timer = window.setTimeout(tick, interval + delay);
    return () => window.clearTimeout(timer);
  }, [count, paused, interval, delay, reduced]);

  // Reached the appended copy of the first logo: snap back to the real first one without animating.
  const onEnd = () => {
    if (index >= count) {
      setAnimate(false);
      setIndex(0);
    }
  };

  const slides = count > 1 ? [...logos, logos[0]!] : logos;
  return (
    <div
      className={`relative overflow-hidden bg-white ${className ?? ""}`}
      onMouseEnter={() => setPaused(true)}
      onMouseLeave={() => setPaused(false)}
      onFocus={() => setPaused(true)}
      onBlur={() => setPaused(false)}
    >
      <div
        className="flex h-full"
        style={{
          transform: `translateX(-${index * 100}%)`,
          transition: animate ? "transform 700ms cubic-bezier(0.65, 0, 0.35, 1)" : "none",
        }}
        onTransitionEnd={onEnd}
      >
        {slides.map((logo, i) => (
          <div key={i} className="flex h-full w-full shrink-0 items-center justify-center px-4 pb-5 pt-3">
            {i <= reached + 1 ? <img
              src={logo.src}
              alt=""
              title={logo.name}
              loading="lazy"
              decoding="async"
              draggable={false}
              className="max-h-full max-w-full select-none object-contain"
            /> : null}
          </div>
        ))}
      </div>
      {count > 1 ? (
        <div className="pointer-events-none absolute inset-x-0 bottom-1.5 flex justify-center gap-1" aria-hidden>
          {logos.map((l, i) => (
            <span key={l.src} className={`h-1 rounded-full transition-all ${i === index % count ? "w-3 bg-slate-500" : "w-1 bg-slate-300"}`} />
          ))}
        </div>
      ) : null}
    </div>
  );
}

"use client";

import React, { useEffect, useState } from "react";

const STEP_MS = 1800;

/** The hero's list of corrections. One row at a time shows its fix landing. */
export function HeroFixes({ fixes }: { fixes: Array<[string, string, string]> }) {
  const [active, setActive] = useState(-1);
  const [paused, setPaused] = useState(false);

  useEffect(() => {
    const motion = window.matchMedia("(prefers-reduced-motion: reduce)");
    let timer: number | undefined;
    const sync = () => {
      window.clearInterval(timer);
      if (motion.matches) {
        setActive(-1);
        return;
      }
      if (paused) return;
      setActive((i) => (i < 0 ? 0 : i));
      timer = window.setInterval(() => setActive((i) => (i + 1) % fixes.length), STEP_MS);
    };
    sync();
    motion.addEventListener("change", sync);
    return () => {
      window.clearInterval(timer);
      motion.removeEventListener("change", sync);
    };
  }, [fixes.length, paused]);

  return (
    <ul className="divide-y divide-line" onMouseEnter={() => setPaused(true)} onMouseLeave={() => setPaused(false)}>
      {fixes.map(([from, to, tag], i) => {
        const on = i === active;
        return (
          <li
            key={from}
            className={`relative flex items-center justify-between gap-4 px-5 py-3.5 transition-colors duration-500 ${
              on ? "bg-paper" : ""
            }`}
          >
            <span
              aria-hidden="true"
              className={`absolute inset-y-3 left-0 w-0.5 rounded-full bg-proof transition-opacity duration-500 ${
                on ? "opacity-100" : "opacity-0"
              }`}
            />
            <span className="inline-flex flex-wrap items-baseline gap-x-2 font-display text-lg sm:text-xl">
              <span className="typo">{from}</span>
              <span aria-hidden="true" className={on ? "text-proof" : "text-ink-faint"}>
                →
              </span>
              <span key={on ? "on" : "off"} className={`text-ink ${on ? "animate-fix" : ""}`}>
                {to}
              </span>
            </span>
            <span
              className={`shrink-0 rounded border px-2 py-0.5 font-mono text-[10px] uppercase tracking-wider transition-colors duration-500 ${
                on ? "border-proof/50 text-proof" : "border-line bg-paper text-ink-faint"
              }`}
            >
              {tag}
            </span>
          </li>
        );
      })}
    </ul>
  );
}

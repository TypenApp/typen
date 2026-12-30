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
              on ? "bg-surface" : ""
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
                on ? "border-proof/50 text-proof" : "border-line bg-surface text-ink-faint"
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

const TAB_EXAMPLES: Array<[string, string]> = [
  ["Thank ", "you"],
  ["See you ", "tomorrow"],
  ["univer", "sity"],
];

/** The hero's Tab example: a suggestion pill appears, Tab is pressed and the word lands. */
export function HeroTab() {
  const [step, setStep] = useState({ i: 0, phase: 0 });

  useEffect(() => {
    const motion = window.matchMedia("(prefers-reduced-motion: reduce)");
    let timer: number | undefined;
    const run = (i: number, phase: number) => {
      setStep({ i, phase });
      const wait = [1500, 260, 1300][phase];
      timer = window.setTimeout(
        () => (phase < 2 ? run(i, phase + 1) : run((i + 1) % TAB_EXAMPLES.length, 0)),
        wait,
      );
    };
    const sync = () => {
      window.clearTimeout(timer);
      if (motion.matches) setStep({ i: 0, phase: 0 });
      else run(0, 0);
    };
    sync();
    motion.addEventListener("change", sync);
    return () => {
      window.clearTimeout(timer);
      motion.removeEventListener("change", sync);
    };
  }, []);

  const [typed, word] = TAB_EXAMPLES[step.i];
  return (
    <span className="flex h-7 items-center whitespace-pre font-mono">
      <span className="sr-only">Thank you, accepted with Tab</span>
      <span aria-hidden="true" className="text-ink">
        {typed}
        {step.phase === 2 && <span className="inline-block animate-fix">{word}</span>}
      </span>
      {step.phase < 2 && (
        <span key={step.i} aria-hidden="true" className="predict-pill predict-pill-sm ml-2.5">
          <span className="font-semibold">{word}</span>
          <span className={`predict-key ${step.phase === 1 ? "predict-key-down" : ""}`}>Tab</span>
        </span>
      )}
    </span>
  );
}

import React from "react";

/**
 * Shared page grammar. Every page opens with a PageHeader and is built from
 * numbered Sections, so Download, Donate and Docs read as one site.
 */

/** Stagger for the `.rise` entrance. */
export function riseDelay(step: number): React.CSSProperties {
  return { "--rise-delay": `${step * 90}ms` } as React.CSSProperties;
}

export function PageHeader({
  eyebrow,
  title,
  lede,
  children,
}: {
  eyebrow: string;
  title: React.ReactNode;
  lede?: React.ReactNode;
  children?: React.ReactNode;
}) {
  return (
    <header className="container-site pb-10 pt-12 sm:pt-16 lg:pb-14 lg:pt-20">
      <p className="eyebrow rise">{eyebrow}</p>
      <div className="mt-4 grid gap-6 lg:grid-cols-12 lg:items-end lg:gap-12">
        <div className={`rise ${lede || children ? "lg:col-span-7" : "lg:col-span-10"}`} style={riseDelay(1)}>
          <h1 className="display text-4xl leading-[1.04] sm:text-5xl xl:text-6xl">{title}</h1>
        </div>
        {(lede || children) && (
          <div className="rise lg:col-span-5" style={riseDelay(2)}>
            {lede && <div className="prose-site text-base sm:text-lg">{lede}</div>}
            {children}
          </div>
        )}
      </div>
    </header>
  );
}

export function Section({
  index,
  title,
  aside,
  id,
  children,
  className = "",
}: {
  index?: string;
  title: React.ReactNode;
  aside?: React.ReactNode;
  id?: string;
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <section id={id} data-section="" className={`container-site scroll-mt-24 py-12 sm:py-16 ${className}`}>
      <div data-section-head="" className="rule flex flex-wrap items-baseline justify-between gap-x-6 gap-y-2 pt-5">
        <h2 className="display text-2xl sm:text-3xl">
          {index && <span className="eyebrow mr-4 align-middle">{index}</span>}
          {title}
        </h2>
        {aside && <div className="text-sm text-ink-muted">{aside}</div>}
      </div>
      <div data-section-body="" className="mt-8">{children}</div>
    </section>
  );
}

/** Secondary detail that stays folded away until someone asks for it. */
export function Disclosure({ summary, children }: { summary: string; children: React.ReactNode }) {
  return (
    <details className="group mt-6">
      <summary className="btn-secondary cursor-pointer list-none border-line hover:border-ink-faint [&::-webkit-details-marker]:hidden">
        {summary}
        <span aria-hidden="true" className="transition-transform group-open:rotate-90">
          ›
        </span>
      </summary>
      <div className="mt-6">{children}</div>
    </details>
  );
}

export interface FaqItem {
  q: string;
  a: React.ReactNode;
}

/** Questions that fold open one at a time. */
export function FaqList({ items }: { items: FaqItem[] }) {
  return (
    <div className="card divide-y divide-line">
      {items.map((f) => (
        <details key={f.q} className="faq group px-6 py-5 sm:px-8">
          <summary className="flex cursor-pointer list-none items-center justify-between gap-4 font-display text-lg text-ink transition-colors hover:text-ink-3 [&::-webkit-details-marker]:hidden">
            {f.q}
            <span
              aria-hidden="true"
              className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-full border border-line text-base text-ink-faint transition duration-300 group-open:rotate-45 group-open:border-proof/50 group-open:text-proof"
            >
              +
            </span>
          </summary>
          <p className="faq-answer mt-3 max-w-3xl text-sm leading-relaxed text-ink-muted">{f.a}</p>
        </details>
      ))}
    </div>
  );
}

/** Before → after, the way the engine sees it. The one visual motif of the brand. */
export function Correction({ from, to, className = "" }: { from: string; to: string; className?: string }) {
  return (
    <span className={`inline-flex flex-wrap items-baseline gap-x-2 ${className}`}>
      <span className="typo">{from}</span>
      <span aria-hidden="true" className="text-ink-faint">
        →
      </span>
      <span className="text-ink">{to}</span>
    </span>
  );
}

export function Check({ children }: { children: React.ReactNode }) {
  return (
    <li className="flex gap-3 text-sm leading-relaxed text-ink-muted">
      <span aria-hidden="true" className="mt-[7px] h-1.5 w-1.5 shrink-0 rounded-full bg-proof" />
      <span>{children}</span>
    </li>
  );
}

export function Dash({ children }: { children: React.ReactNode }) {
  return (
    <li className="flex gap-3 text-sm leading-relaxed text-ink-muted">
      <span aria-hidden="true" className="mt-[10px] h-px w-3 shrink-0 bg-line-strong" />
      <span>{children}</span>
    </li>
  );
}

/**
 * Small uppercase tag for a platform's maturity. `beta` and `alpha` are drawn in
 * the proof red so they read as a caution; `stable` and `coming-soon` stay quiet.
 */
export function StatusBadge({
  status,
  className = "",
}: {
  status: "stable" | "beta" | "alpha" | "coming-soon";
  className?: string;
}) {
  const tone =
    status === "beta" || status === "alpha"
      ? "border-proof/50 text-proof"
      : "border-line text-ink-faint";
  const label = status === "coming-soon" ? "coming soon" : status;
  return (
    <span
      className={`inline-flex items-center rounded border px-1.5 py-px font-mono text-[10px] uppercase leading-4 tracking-wider ${tone} ${className}`}
    >
      {label}
    </span>
  );
}

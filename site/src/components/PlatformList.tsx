"use client";

import React, { useEffect } from "react";
import { AVAILABLE_PLATFORMS, PLATFORM_RELEASES, type PlatformId } from "@/data/releases";
import { usePlatform } from "./usePlatform";

/** The platform blocks of /download, with the visitor's own platform first. */
export function PlatformList({ blocks }: { blocks: { id: PlatformId; node: React.ReactNode }[] }) {
  const platform = usePlatform();
  const mine = blocks.find((b) => b.id === platform);
  const ordered = mine ? [mine, ...blocks.filter((b) => b !== mine)] : blocks;
  const missing = mine ? undefined : PLATFORM_RELEASES.find((p) => p.id === platform);

  useEffect(() => {
    // Reordering moves the blocks, so land on the requested anchor again.
    const id = window.location.hash.slice(1);
    if (platform && id) document.getElementById(id)?.scrollIntoView({ behavior: "instant" });
  }, [platform]);

  return (
    <>
      {missing && AVAILABLE_PLATFORMS.length > 0 && (
        <div className="card border-proof/40 bg-proof-soft p-5 text-sm leading-relaxed text-ink" role="status">
          <p className="font-display text-lg">Typen for {missing.osName} isn&apos;t available yet</p>
          <p className="mt-1 text-ink-muted">
            This release has builds for {AVAILABLE_PLATFORMS.map((p) => p.osName).join(" and ")}. You can still
            download one of those below for another computer.
          </p>
        </div>
      )}
      {platform === "mobile" && (
        <div className="card bg-paper-1 p-5 text-sm leading-relaxed" role="status">
          <p className="font-display text-lg text-ink">Typen runs on desktop</p>
          <p className="mt-1 text-ink-muted">Open typen.org/download on your computer to install it.</p>
        </div>
      )}
      {ordered.map((b, i) => (
        <React.Fragment key={b.id}>
          {mine && i === 1 && <p className="eyebrow pt-6">Other platforms</p>}
          <div
            className={
              b === mine
                ? "overflow-hidden rounded-lg border border-proof/60 [&>section]:rounded-none [&>section]:border-0"
                : undefined
            }
          >
            {b === mine && (
              <p className="bg-proof-soft px-6 py-2 font-mono text-[11px] font-medium uppercase tracking-[0.18em] text-proof sm:px-8">
                For your device
              </p>
            )}
            {b.node}
          </div>
        </React.Fragment>
      ))}
    </>
  );
}

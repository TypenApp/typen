"use client";

import React from "react";
import Link from "next/link";
import { AVAILABLE_PLATFORMS } from "@/data/releases";
import { DownloadIcon } from "./Icons";
import { usePlatform } from "./usePlatform";

/** Opens the download page, naming the visitor's platform when there is a build for it. */
export function DownloadButton({ className = "" }: { className?: string }) {
  const platform = usePlatform();
  const match = AVAILABLE_PLATFORMS.find((p) => p.id === platform);
  return (
    <Link href="/download" className={`btn-primary h-12 gap-2.5 px-6 text-[15px] ${className}`}>
      <DownloadIcon size={17} />
      {match ? `Download for ${match.osName}` : "Download Typen"}
    </Link>
  );
}

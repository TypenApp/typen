"use client";

import { useEffect, useState } from "react";
import { detectPlatform, type NavigatorInfo, type VisitorPlatform } from "@/lib/platform";

/** The visitor's platform, or null until the page has loaded in the browser. */
export function usePlatform(): VisitorPlatform | null {
  const [platform, setPlatform] = useState<VisitorPlatform | null>(null);
  useEffect(() => {
    setPlatform(detectPlatform(navigator as NavigatorInfo));
  }, []);
  return platform;
}

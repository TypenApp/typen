import type { PlatformId } from "@/data/releases";

/** What the visitor is browsing on. `mobile` covers phones and tablets; `other` anything unrecognised. */
export type VisitorPlatform = PlatformId | "mobile" | "other";

export interface NavigatorInfo {
  userAgent: string;
  platform?: string;
  maxTouchPoints?: number;
  userAgentData?: { platform?: string; mobile?: boolean };
}

export function detectPlatform(nav: NavigatorInfo): VisitorPlatform {
  const ua = nav.userAgent || "";
  const hint = (nav.userAgentData?.platform || nav.platform || "").toLowerCase();
  const touch = nav.maxTouchPoints ?? 0;

  if (nav.userAgentData?.mobile || /android|iphone|ipad|ipod|mobile/i.test(ua) || hint === "android") {
    return "mobile";
  }
  if (/cros/i.test(ua) || hint.includes("chrome os") || hint.includes("chromeos")) return "other";
  if (/windows/i.test(ua) || hint.startsWith("win")) return "windows";
  if (/macintosh|mac os x/i.test(ua) || hint.startsWith("mac")) {
    // iPadOS asks for desktop sites and calls itself a Mac; only the touch screen gives it away.
    return touch > 1 ? "mobile" : "macos";
  }
  if (/linux|x11/i.test(ua) || hint.startsWith("linux")) return "linux";
  return "other";
}

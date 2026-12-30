"use client";

import { useEffect } from "react";
import { usePathname } from "next/navigation";

/**
 * Reveals sections and cards as they scroll into view. Content is visible by default: only
 * elements still below the fold are held back, and only once this script is running.
 */
export function Motion() {
  const pathname = usePathname();

  useEffect(() => {
    const main = document.querySelector("main");
    if (!main || typeof IntersectionObserver === "undefined") return;
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;

    const held = new Set<HTMLElement>();
    const io = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) {
          if (!entry.isIntersecting) continue;
          const el = entry.target as HTMLElement;
          el.dataset.reveal = "in";
          io.unobserve(el);
        }
      },
      { rootMargin: "0px 0px -8% 0px", threshold: 0.05 },
    );

    const hold = (el: HTMLElement, delay: number) => {
      if (el.dataset.reveal || el.getBoundingClientRect().top < window.innerHeight * 0.92) return;
      el.dataset.reveal = "wait";
      el.style.setProperty("--reveal-delay", `${delay}ms`);
      held.add(el);
      io.observe(el);
    };

    for (const section of Array.from(main.querySelectorAll<HTMLElement>("[data-section]"))) {
      const head = section.querySelector<HTMLElement>(":scope > [data-section-head]");
      const body = section.querySelector<HTMLElement>(":scope > [data-section-body]");
      if (head) hold(head, 0);
      if (!body) continue;
      for (const child of Array.from(body.children) as HTMLElement[]) {
        const items = Array.from(child.children) as HTMLElement[];
        const grid = child.classList.contains("grid") && !child.classList.contains("card");
        if (grid && items.length > 1) {
          items.forEach((item, i) => hold(item, (i % 4) * 80));
        } else {
          hold(child, 60);
        }
      }
    }

    return () => {
      io.disconnect();
      for (const el of held) {
        delete el.dataset.reveal;
        el.style.removeProperty("--reveal-delay");
      }
    };
  }, [pathname]);

  return null;
}

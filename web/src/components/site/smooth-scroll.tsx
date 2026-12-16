"use client";

import Lenis from "lenis";
import { useEffect } from "react";

// D39: smooth scrolling on the marketing page only, and never with reduced motion. Also makes section links
// ("#faq") land below the sticky header and move keyboard focus to the section, so Tab continues from there.
export function SmoothScroll() {
  useEffect(() => {
    const reduceMotion = matchMedia("(prefers-reduced-motion: reduce)").matches;
    const lenis = reduceMotion ? null : new Lenis({ duration: 1.05, smoothWheel: true });
    let frame = 0;
    const tick = (time: number) => {
      lenis?.raf(time);
      frame = requestAnimationFrame(tick);
    };
    if (lenis) frame = requestAnimationFrame(tick);

    const onClick = (event: MouseEvent) => {
      const link = (event.target as Element | null)?.closest<HTMLAnchorElement>('a[href^="#"]');
      const id = link?.getAttribute("href")?.slice(1);
      const target = id ? document.getElementById(id) : null;
      if (!target) return;
      event.preventDefault();
      dispatchEvent(new Event("claimwise:jump")); // the phone menu closes
      // No offset here: both Lenis and scrollIntoView already stop scroll-padding-top (base.css) below the header
      if (lenis) lenis.scrollTo(target);
      else target.scrollIntoView({ behavior: reduceMotion ? "auto" : "smooth" });
      target.setAttribute("tabindex", "-1");
      target.focus({ preventScroll: true });
    };
    document.addEventListener("click", onClick);

    return () => {
      document.removeEventListener("click", onClick);
      cancelAnimationFrame(frame);
      lenis?.destroy(); // leaving the page: the app scrolls normally (D39)
    };
  }, []);

  return null;
}

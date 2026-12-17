"use client";

import { useEffect, useRef } from "react";

const INTERACTIVE = 'a, button, summary, label, [role="tab"], [role="radio"]';

// D39: a ring that follows the mouse on the marketing page, a little behind, and grows over things you can click.
// Mouse devices only, never with reduced motion, and never instead of the normal cursor.
export function CursorRing() {
  const ring = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const element = ring.current;
    const finePointer = matchMedia("(hover: hover) and (pointer: fine)").matches;
    const reduceMotion = matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (!element || !finePointer || reduceMotion) return;

    let x = 0;
    let y = 0;
    let cx = 0;
    let cy = 0;
    let visible = false;
    let frame = 0;
    const onMove = (event: PointerEvent) => {
      x = event.clientX;
      y = event.clientY;
      if (!visible) {
        visible = true;
        cx = x;
        cy = y;
        element.classList.add("is-on");
      }
    };
    const onOver = (event: PointerEvent) => {
      element.classList.toggle("is-link", Boolean((event.target as Element | null)?.closest(INTERACTIVE)));
    };
    const onLeave = () => {
      visible = false;
      element.classList.remove("is-on");
    };
    const follow = () => {
      cx += (x - cx) * 0.22;
      cy += (y - cy) * 0.22;
      // The `translate` property, not `transform`: CSS applies `translate` after the hover `scale` (1.6), so the ring
      // grows around its own centre. With `transform`, the scale also stretched the position: at x=1000 the ring sat
      // at x=1600, hundreds of pixels from the mouse.
      element.style.translate = `${cx}px ${cy}px`;
      frame = requestAnimationFrame(follow);
    };
    addEventListener("pointermove", onMove, { passive: true });
    document.addEventListener("pointerover", onOver);
    document.documentElement.addEventListener("pointerleave", onLeave);
    frame = requestAnimationFrame(follow);
    return () => {
      removeEventListener("pointermove", onMove);
      document.removeEventListener("pointerover", onOver);
      document.documentElement.removeEventListener("pointerleave", onLeave);
      cancelAnimationFrame(frame);
    };
  }, []);

  return <div ref={ring} className="cursor" aria-hidden="true" />;
}

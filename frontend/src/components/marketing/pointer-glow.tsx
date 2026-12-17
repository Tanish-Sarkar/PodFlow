"use client";

import { useEffect, useRef } from "react";

export function PointerGlow() {
  const glow = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const element = glow.current;
    const media = window.matchMedia("(hover: hover) and (pointer: fine) and (prefers-reduced-motion: no-preference)");
    if (!element || !media.matches) return;

    let frame = 0;
    let x = 0;
    let y = 0;
    let targetX = 0;
    let targetY = 0;
    let initialized = false;
    let activeSurface: HTMLElement | null = null;
    function animate() {
      x += (targetX - x) * 0.18;
      y += (targetY - y) * 0.18;
      element!.style.transform = `translate3d(${x}px, ${y}px, 0)`;
      if (Math.abs(targetX - x) + Math.abs(targetY - y) > 0.2) {
        frame = requestAnimationFrame(animate);
      } else {
        frame = 0;
      }
    }
    function move(event: PointerEvent) {
      if (event.pointerType !== "mouse") return;
      targetX = event.clientX;
      targetY = event.clientY;
      if (!initialized) {
        x = targetX;
        y = targetY;
        initialized = true;
      }
      const target = event.target instanceof Element ? event.target : null;
      const surface = target?.closest<HTMLElement>(".journey-panel, .research-callout") ?? null;
      if (activeSurface !== surface) {
        if (activeSurface) delete activeSurface.dataset.pointerActive;
        activeSurface = surface;
      }
      if (surface) {
        const bounds = surface.getBoundingClientRect();
        surface.style.setProperty("--pointer-x", `${event.clientX - bounds.left}px`);
        surface.style.setProperty("--pointer-y", `${event.clientY - bounds.top}px`);
        surface.dataset.pointerActive = "true";
      }
      const overCard = Boolean(target?.closest(".sample-citation, .product-preview figure, .faq-item"));
      element!.dataset.visible = surface ? "false" : "true";
      element!.dataset.card = String(overCard);
      if (!frame) frame = requestAnimationFrame(animate);
    }
    function leave() {
      element!.dataset.visible = "false";
      if (activeSurface) delete activeSurface.dataset.pointerActive;
      activeSurface = null;
      initialized = false;
    }
    window.addEventListener("pointermove", move, { passive: true });
    document.documentElement.addEventListener("pointerleave", leave);
    window.addEventListener("blur", leave);
    return () => {
      cancelAnimationFrame(frame);
      if (activeSurface) delete activeSurface.dataset.pointerActive;
      window.removeEventListener("pointermove", move);
      document.documentElement.removeEventListener("pointerleave", leave);
      window.removeEventListener("blur", leave);
    };
  }, []);

  return <div ref={glow} className="pointer-glow" aria-hidden="true"><span /></div>;
}

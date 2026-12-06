import { useEffect, useRef, type RefObject } from "react";

/** Distance minimale (px), geste nettement horizontal, et pas trop lent. */
const MIN_DX = 60;
const RATIO = 1.6;
const MAX_MS = 700;

/** Un parent défile de côté (barre du bas, tableau…) : le geste lui appartient. */
function scrollsSideways(el: Element | null, stop: Element): boolean {
  for (let n = el; n && n !== stop; n = n.parentElement) {
    if (n.scrollWidth > n.clientWidth + 1) {
      const o = getComputedStyle(n).overflowX;
      if (o === "auto" || o === "scroll") return true;
    }
  }
  return false;
}

/**
 * Balayage gauche/droite sur `ref`. `onSwipe(+1)` quand le doigt part vers la gauche
 * (suivant), `onSwipe(-1)` vers la droite (précédent).
 * Ignoré : multi-doigts, champs de saisie, zones qui défilent de côté, et tout ce qui
 * est dans un élément `data-swipe="local"` quand `skipLocal` (il gère son propre geste).
 * `onlyLocal` : à l'inverse, seuls les gestes commencés dans un `data-swipe="local"` comptent.
 */
export function useSwipe(
  ref: RefObject<HTMLElement | null>,
  onSwipe: (dir: 1 | -1) => void,
  skipLocal = false,
  onlyLocal = false,
) {
  const cb = useRef(onSwipe);
  cb.current = onSwipe;
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    let start: { x: number; y: number; t: number } | null = null;

    const down = (e: TouchEvent) => {
      const target = e.target as Element;
      if (
        e.touches.length !== 1 ||
        target.closest("input, textarea, select, [contenteditable], dialog, [role=dialog], .no-swipe") ||
        (skipLocal && target.closest('[data-swipe="local"]')) ||
        (onlyLocal && !target.closest('[data-swipe="local"]')) ||
        scrollsSideways(target, el)
      ) {
        start = null;
        return;
      }
      start = { x: e.touches[0].clientX, y: e.touches[0].clientY, t: Date.now() };
    };
    const up = (e: TouchEvent) => {
      if (!start) return;
      const dx = e.changedTouches[0].clientX - start.x;
      const dy = e.changedTouches[0].clientY - start.y;
      const quick = Date.now() - start.t < MAX_MS;
      start = null;
      if (quick && Math.abs(dx) >= MIN_DX && Math.abs(dx) > RATIO * Math.abs(dy)) cb.current(dx < 0 ? 1 : -1);
    };
    const cancel = () => (start = null);

    el.addEventListener("touchstart", down, { passive: true });
    el.addEventListener("touchend", up, { passive: true });
    el.addEventListener("touchcancel", cancel, { passive: true });
    return () => {
      el.removeEventListener("touchstart", down);
      el.removeEventListener("touchend", up);
      el.removeEventListener("touchcancel", cancel);
    };
  }, [ref, skipLocal, onlyLocal]);
}

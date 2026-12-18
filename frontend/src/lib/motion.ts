import { useLayoutEffect, useRef } from "react";

type Id = string | number;

export function prefersReducedMotion(): boolean {
  return typeof window !== "undefined" && window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
}

/**
 * Ids that appeared after the list first loaded. The first load is treated as
 * history (nothing animates); every id is marked fresh at most once, so a
 * re-render or refetch never replays an animation and duplicates are ignored.
 */
export function useFreshIds(ids: readonly Id[] | undefined): ReadonlySet<Id> {
  const seen = useRef<Set<Id> | null>(null);
  const fresh = useRef<Set<Id>>(new Set());
  if (ids) {
    if (seen.current === null) {
      seen.current = new Set(ids);
    } else {
      for (const id of ids) {
        if (!seen.current.has(id)) {
          seen.current.add(id);
          fresh.current.add(id);
        }
      }
    }
  }
  return fresh.current;
}

/**
 * FLIP layout animation for a keyed list: items that already existed glide to
 * their new position instead of jumping when something is inserted above them.
 * Attach `register(id)` as the ref of each item.
 */
export function useFlip(ids: readonly Id[] | undefined, duration = 550) {
  const nodes = useRef(new Map<Id, HTMLElement>());
  const last = useRef(new Map<Id, number>());

  useLayoutEffect(() => {
    const reduce = prefersReducedMotion();
    const next = new Map<Id, number>();
    nodes.current.forEach((el, id) => {
      if (!el.isConnected) {
        nodes.current.delete(id);
        return;
      }
      const top = el.offsetTop; // layout position, unaffected by scrolling
      next.set(id, top);
      const before = last.current.get(id);
      if (!reduce && before !== undefined && Math.abs(before - top) > 1 && el.animate) {
        el.animate([{ transform: `translateY(${before - top}px)` }, { transform: "translateY(0)" }], {
          duration,
          easing: "cubic-bezier(0.22, 1, 0.36, 1)",
        });
      }
    });
    last.current = next;
  }, [ids, duration]);

  return (id: Id) => (el: HTMLElement | null) => {
    if (el) nodes.current.set(id, el);
    else nodes.current.delete(id);
  };
}

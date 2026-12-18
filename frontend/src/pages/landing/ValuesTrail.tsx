import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";

/**
 * Three cards traced one after another by a single orange line.
 *
 * The SVG overlay is built from the cards' measured boxes, so the outline
 * sits exactly on each card border at any width. Each card's outline starts
 * and ends at the same point (bottom-centre side by side, left-middle when
 * stacked) and a connector joins that point to the next card's, so the line
 * reads as one continuous journey: card 1 → connector → card 2 → connector →
 * card 3, a short hold, a fade, then it loops.
 */

const RADIUS = 24; // matches rounded-3xl on the cards
const CARD_MS = 1800;
const LINK_MS = 650;
const HOLD_MS = 1300;
const FADE_MS = 600;
const REST_MS = 500;

type Box = { l: number; t: number; r: number; b: number };
type Geometry = { w: number; h: number; boxes: Box[]; vertical: boolean };

function cardPath(x: Box, vertical: boolean): string {
  const { l, t, r, b } = x;
  const k = Math.min(RADIUS, (r - l) / 2, (b - t) / 2);
  if (vertical) {
    const cy = (t + b) / 2;
    return `M${l},${cy} V${t + k} A${k},${k} 0 0 1 ${l + k},${t} H${r - k} A${k},${k} 0 0 1 ${r},${t + k} V${b - k} A${k},${k} 0 0 1 ${r - k},${b} H${l + k} A${k},${k} 0 0 1 ${l},${b - k} V${cy}`;
  }
  const cx = (l + r) / 2;
  return `M${cx},${b} H${l + k} A${k},${k} 0 0 1 ${l},${b - k} V${t + k} A${k},${k} 0 0 1 ${l + k},${t} H${r - k} A${k},${k} 0 0 1 ${r},${t + k} V${b - k} A${k},${k} 0 0 1 ${r - k},${b} H${cx}`;
}

function linkPath(a: Box, c: Box, vertical: boolean): string {
  const q = 10;
  if (vertical) {
    const x = Math.min(a.l, c.l) - 14;
    const y1 = (a.t + a.b) / 2;
    const y2 = (c.t + c.b) / 2;
    return `M${a.l},${y1} H${x + q} Q${x},${y1} ${x},${y1 + q} V${y2 - q} Q${x},${y2} ${x + q},${y2} H${c.l}`;
  }
  const y = Math.max(a.b, c.b) + 22;
  const x1 = (a.l + a.r) / 2;
  const x2 = (c.l + c.r) / 2;
  return `M${x1},${a.b} V${y - q} Q${x1},${y} ${x1 + q},${y} H${x2 - q} Q${x2},${y} ${x2},${y - q} V${c.b}`;
}

export function ValuesTrail({ cards }: { cards: ReactNode[] }) {
  const wrap = useRef<HTMLDivElement>(null);
  const cardRefs = useRef<(HTMLDivElement | null)[]>([]);
  const segRefs = useRef<(SVGPathElement | null)[]>([]);
  const groupRef = useRef<SVGGElement>(null);
  const [geo, setGeo] = useState<Geometry | null>(null);
  const [inView, setInView] = useState(false);
  const [reduced, setReduced] = useState(false);

  useEffect(() => {
    const mq = window.matchMedia("(prefers-reduced-motion: reduce)");
    const update = () => setReduced(mq.matches);
    update();
    mq.addEventListener("change", update);
    return () => mq.removeEventListener("change", update);
  }, []);

  // Measure the cards relative to the wrapper whenever anything resizes.
  useLayoutEffect(() => {
    const el = wrap.current;
    if (!el) return;
    const measure = () => {
      const base = el.getBoundingClientRect();
      const boxes = cardRefs.current.filter(Boolean).map((c) => {
        const r = c!.getBoundingClientRect();
        // Half a pixel in, so a 2px stroke sits centred on the 1px border.
        return { l: r.left - base.left + 0.5, t: r.top - base.top + 0.5, r: r.right - base.left - 0.5, b: r.bottom - base.top - 0.5 };
      });
      if (boxes.length < 2) return;
      const vertical = boxes[1].t > boxes[0].b - 1;
      setGeo({ w: base.width, h: base.height, boxes, vertical });
    };
    measure();
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    cardRefs.current.forEach((c) => c && ro.observe(c));
    return () => ro.disconnect();
  }, [cards.length]);

  // Only animate while the section is on screen.
  useEffect(() => {
    const el = wrap.current;
    if (!el) return;
    const io = new IntersectionObserver(([e]) => setInView(e.isIntersecting), { threshold: 0.25 });
    io.observe(el);
    return () => io.disconnect();
  }, []);

  // Drive the dash offsets directly (no React re-render per frame).
  useEffect(() => {
    if (!geo) return;
    const segs = segRefs.current;
    const durations = geo.boxes.flatMap((_, i) => (i < geo.boxes.length - 1 ? [CARD_MS, LINK_MS] : [CARD_MS]));
    const drawTotal = durations.reduce((a, d) => a + d, 0);
    const cycle = drawTotal + HOLD_MS + FADE_MS + REST_MS;
    const setSeg = (i: number, p: number) => {
      const s = segs[i];
      if (!s) return;
      s.style.strokeDashoffset = String(1 - p);
      s.style.opacity = p > 0 ? "1" : "0";
    };
    const setActive = (idx: number) => {
      cardRefs.current.forEach((c, i) => c && (c.dataset.active = String(i === idx)));
    };

    if (reduced) {
      durations.forEach((_, i) => setSeg(i, 1));
      if (groupRef.current) groupRef.current.style.opacity = "1";
      setActive(-1);
      return;
    }
    if (!inView) {
      durations.forEach((_, i) => setSeg(i, 0));
      setActive(-1);
      return;
    }

    let raf = 0;
    const start = performance.now();
    const ease = (x: number) => (x < 0.5 ? 2 * x * x : 1 - Math.pow(-2 * x + 2, 2) / 2);
    const frame = (now: number) => {
      const t = (now - start) % cycle;
      let acc = 0;
      let activeCard = -1;
      durations.forEach((d, i) => {
        const p = Math.min(1, Math.max(0, (t - acc) / d));
        setSeg(i, i % 2 === 0 ? ease(p) : p);
        if (i % 2 === 0 && t >= acc && t < acc + d) activeCard = i / 2;
        acc += d;
      });
      if (t >= drawTotal && t < drawTotal + HOLD_MS) activeCard = geo.boxes.length - 1;
      setActive(activeCard);
      const fadeStart = drawTotal + HOLD_MS;
      const opacity = t < fadeStart ? 1 : t < fadeStart + FADE_MS ? 1 - (t - fadeStart) / FADE_MS : 0;
      if (groupRef.current) groupRef.current.style.opacity = String(opacity);
      raf = requestAnimationFrame(frame);
    };
    raf = requestAnimationFrame(frame);
    return () => cancelAnimationFrame(raf);
  }, [geo, inView, reduced]);

  const segments: string[] = [];
  if (geo) {
    geo.boxes.forEach((box, i) => {
      segments.push(cardPath(box, geo.vertical));
      if (i < geo.boxes.length - 1) segments.push(linkPath(box, geo.boxes[i + 1], geo.vertical));
    });
  }

  return (
    <div ref={wrap} className="relative">
      <div className="grid gap-6 pl-5 md:grid-cols-3 md:gap-8 md:pl-0">
        {cards.map((card, i) => (
          <div
            key={i}
            ref={(el) => {
              cardRefs.current[i] = el;
            }}
            data-active="false"
            className="cp-value-card rounded-3xl border border-cp-border bg-cp-white p-7 transition-colors duration-500 sm:p-8"
          >
            {card}
          </div>
        ))}
      </div>
      {geo && (
        <svg
          className="pointer-events-none absolute left-0 top-0 overflow-visible"
          width={geo.w}
          height={geo.h}
          viewBox={`0 0 ${geo.w} ${geo.h}`}
          aria-hidden
        >
          <g ref={groupRef}>
            {segments.map((d, i) => (
              <path
                key={i}
                ref={(el) => {
                  segRefs.current[i] = el;
                }}
                d={d}
                pathLength={1}
                fill="none"
                stroke="#FD5201"
                strokeWidth={2}
                strokeLinecap="round"
                strokeLinejoin="round"
                strokeDasharray="1 1"
                style={{ strokeDashoffset: 1, opacity: 0 }}
              />
            ))}
          </g>
        </svg>
      )}
    </div>
  );
}

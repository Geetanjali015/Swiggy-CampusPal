// Flat food and campus illustrations for the public homepage. Hand-drawn SVG,
// so the page needs no stock photography or external image requests.

type ArtProps = { className?: string };

export function Pizza({ className }: ArtProps) {
  return (
    <svg viewBox="0 0 120 120" className={className} aria-hidden>
      <circle cx="60" cy="60" r="56" fill="#E9A54B" />
      <circle cx="60" cy="60" r="48" fill="#D9452B" />
      <circle cx="60" cy="60" r="45" fill="#FFCF5C" />
      <g fill="#FFE29A">
        <circle cx="42" cy="40" r="7" /><circle cx="78" cy="50" r="6" /><circle cx="52" cy="78" r="8" /><circle cx="82" cy="80" r="5" />
      </g>
      <g fill="#C2362A">
        <circle cx="48" cy="52" r="7" /><circle cx="72" cy="36" r="6" /><circle cx="76" cy="68" r="7" /><circle cx="40" cy="74" r="6" /><circle cx="62" cy="88" r="5" />
      </g>
      <g fill="#3E9B4F">
        <ellipse cx="62" cy="56" rx="5" ry="2.6" transform="rotate(-30 62 56)" />
        <ellipse cx="34" cy="60" rx="5" ry="2.6" transform="rotate(40 34 60)" />
        <ellipse cx="88" cy="58" rx="5" ry="2.6" transform="rotate(10 88 58)" />
      </g>
      <g stroke="#E9A54B" strokeWidth="2">
        <line x1="60" y1="12" x2="60" y2="108" /><line x1="12" y1="60" x2="108" y2="60" />
        <line x1="26" y1="26" x2="94" y2="94" /><line x1="94" y1="26" x2="26" y2="94" />
      </g>
    </svg>
  );
}

export function Burger({ className }: ArtProps) {
  return (
    <svg viewBox="0 0 120 120" className={className} aria-hidden>
      <path d="M16 54c0-22 20-36 44-36s44 14 44 36z" fill="#E9A23B" />
      <g fill="#FFF3D6">
        <ellipse cx="40" cy="34" rx="3" ry="1.6" /><ellipse cx="58" cy="28" rx="3" ry="1.6" /><ellipse cx="76" cy="34" rx="3" ry="1.6" /><ellipse cx="50" cy="42" rx="3" ry="1.6" /><ellipse cx="70" cy="44" rx="3" ry="1.6" />
      </g>
      <path d="M12 58c6-6 10 4 16-2s10 4 16-2 10 4 16-2 10 4 16-2 10 4 16-2 10 4 16-2v6H12z" fill="#5DB24F" />
      <path d="M14 62h92l-10 10H24z" fill="#FFC93C" />
      <rect x="14" y="66" width="92" height="14" rx="7" fill="#7A3E1D" />
      <rect x="18" y="80" width="84" height="5" rx="2.5" fill="#E2463A" />
      <path d="M16 86h88c0 10-8 16-20 16H36c-12 0-20-6-20-16z" fill="#E9A23B" />
    </svg>
  );
}

export function Fries({ className }: ArtProps) {
  return (
    <svg viewBox="0 0 120 120" className={className} aria-hidden>
      <g fill="#FFCB45" stroke="#F2A91E" strokeWidth="1.5">
        <rect x="36" y="14" width="9" height="54" rx="3" transform="rotate(-10 40 40)" />
        <rect x="48" y="8" width="9" height="58" rx="3" />
        <rect x="60" y="12" width="9" height="56" rx="3" transform="rotate(6 64 40)" />
        <rect x="72" y="18" width="9" height="50" rx="3" transform="rotate(14 76 40)" />
        <rect x="42" y="20" width="9" height="48" rx="3" transform="rotate(4 46 40)" />
        <rect x="66" y="22" width="9" height="46" rx="3" transform="rotate(-6 70 40)" />
      </g>
      <path d="M28 50h64l-8 58H36z" fill="#FD5201" />
      <path d="M28 50c10 8 22 10 32 10s22-2 32-10" fill="#E04800" />
      <circle cx="60" cy="82" r="10" fill="#FEFEFD" />
      <path d="M55 82l4 4 7-8" stroke="#FD5201" strokeWidth="3" fill="none" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

export function Biryani({ className }: ArtProps) {
  return (
    <svg viewBox="0 0 120 120" className={className} aria-hidden>
      <ellipse cx="60" cy="98" rx="48" ry="8" fill="#000" opacity=".08" />
      <path d="M14 56h92c0 26-20 42-46 42S14 82 14 56z" fill="#B5612A" />
      <path d="M14 56h92c0 4-1 8-2 11H16c-1-3-2-7-2-11z" fill="#9A4E1F" />
      <ellipse cx="60" cy="56" rx="46" ry="10" fill="#8E4519" />
      <path d="M20 56c4-18 20-30 40-30s36 12 40 30z" fill="#F7E6B8" />
      <g fill="#F2A33A">
        <rect x="34" y="40" width="6" height="2.4" rx="1.2" transform="rotate(-20 37 41)" /><rect x="52" y="34" width="6" height="2.4" rx="1.2" transform="rotate(15 55 35)" />
        <rect x="70" y="42" width="6" height="2.4" rx="1.2" transform="rotate(-10 73 43)" /><rect x="44" y="48" width="6" height="2.4" rx="1.2" transform="rotate(30 47 49)" />
        <rect x="80" y="50" width="6" height="2.4" rx="1.2" /><rect x="60" y="48" width="6" height="2.4" rx="1.2" transform="rotate(-35 63 49)" />
      </g>
      <path d="M58 30c8-2 16 4 16 12s-8 10-14 8-10-6-10-11 3-8 8-9z" fill="#A4471E" />
      <g fill="#3E9B4F">
        <ellipse cx="40" cy="32" rx="6" ry="3" transform="rotate(-30 40 32)" /><ellipse cx="82" cy="34" rx="6" ry="3" transform="rotate(25 82 34)" />
      </g>
      <circle cx="30" cy="48" r="4" fill="#FEFEFD" /><circle cx="30" cy="48" r="2" fill="#FFC93C" />
    </svg>
  );
}

export function FoodBox({ className }: ArtProps) {
  return (
    <svg viewBox="0 0 120 120" className={className} aria-hidden>
      <path d="M44 30c0-10 7-16 16-16s16 6 16 16" fill="none" stroke="#B87A3A" strokeWidth="4" strokeLinecap="round" />
      <path d="M22 34h76l-6 72H28z" fill="#F1D2A8" />
      <path d="M22 34h76l-1 10H23z" fill="#E4BC88" />
      <rect x="27" y="58" width="66" height="22" fill="#FD5201" />
      <circle cx="60" cy="69" r="7" fill="#FEFEFD" />
      <path d="M56 70a4 4 0 0 0 8 0z" fill="#FD5201" />
    </svg>
  );
}

export function Drink({ className }: ArtProps) {
  return (
    <svg viewBox="0 0 120 120" className={className} aria-hidden>
      <path d="M66 6l-8 30" stroke="#282C3F" strokeWidth="4" strokeLinecap="round" />
      <path d="M32 32h56l-7 76H39z" fill="#FBC8A9" />
      <path d="M34 52h52l-4 40H38z" fill="#FD5201" />
      <rect x="28" y="26" width="64" height="10" rx="5" fill="#FEFEFD" stroke="#ECECEC" />
    </svg>
  );
}

/** Three stacked takeaway boxes: "the whole crew's order". */
export function BoxStack({ className }: ArtProps) {
  return (
    <svg viewBox="0 0 160 120" className={className} aria-hidden>
      <ellipse cx="80" cy="112" rx="64" ry="6" fill="#000" opacity=".06" />
      <g transform="translate(6 40)"><FoodBoxShape /></g>
      <g transform="translate(86 40)"><FoodBoxShape /></g>
      <g transform="translate(46 2)"><FoodBoxShape /></g>
    </svg>
  );
}

function FoodBoxShape() {
  return (
    <g>
      <path d="M8 18h52l-4 50H12z" fill="#F1D2A8" />
      <path d="M8 18h52l-1 7H9z" fill="#E4BC88" />
      <rect x="12" y="34" width="44" height="14" fill="#FD5201" />
      <circle cx="34" cy="41" r="4.5" fill="#FEFEFD" />
      <path d="M24 18c0-6 4-10 10-10s10 4 10 10" fill="none" stroke="#B87A3A" strokeWidth="3" />
    </g>
  );
}

/** A pizza with one slice pulled out: "everyone gets what they want". */
export function SharedPizza({ className }: ArtProps) {
  return (
    <svg viewBox="0 0 160 120" className={className} aria-hidden>
      <ellipse cx="80" cy="112" rx="64" ry="6" fill="#000" opacity=".06" />
      <g transform="translate(20 6)">
        <path d="M50 50L50 2A48 48 0 1 0 92 74z" fill="#E9A54B" />
        <path d="M50 50L50 9A41 41 0 1 0 86 70z" fill="#FFCF5C" />
        <g fill="#C2362A"><circle cx="30" cy="40" r="6" /><circle cx="40" cy="72" r="6" /><circle cx="64" cy="80" r="5" /><circle cx="22" cy="62" r="4" /></g>
        <g fill="#3E9B4F"><ellipse cx="44" cy="28" rx="4" ry="2" /><ellipse cx="56" cy="64" rx="4" ry="2" transform="rotate(30 56 64)" /></g>
      </g>
      <g transform="translate(86 14) rotate(18)">
        <path d="M0 0L42 24A48 48 0 0 0 46 0z" fill="#E9A54B" />
        <path d="M4 3L38 22A41 41 0 0 0 41 3z" fill="#FFCF5C" />
        <circle cx="28" cy="10" r="4.5" fill="#C2362A" />
      </g>
    </svg>
  );
}

/** A receipt split into three exact shares. */
export function SplitBill({ className }: ArtProps) {
  return (
    <svg viewBox="0 0 160 120" className={className} aria-hidden>
      <ellipse cx="80" cy="112" rx="64" ry="6" fill="#000" opacity=".06" />
      <path d="M36 6h64v98l-8-6-8 6-8-6-8 6-8-6-8 6-8-6-8 6z" fill="#FEFEFD" stroke="#ECECEC" strokeWidth="2" />
      <rect x="46" y="18" width="30" height="5" rx="2.5" fill="#282C3F" />
      <g fill="#D7D8DD"><rect x="46" y="32" width="44" height="4" rx="2" /><rect x="46" y="42" width="36" height="4" rx="2" /><rect x="46" y="52" width="40" height="4" rx="2" /></g>
      <rect x="46" y="68" width="44" height="2" fill="#ECECEC" />
      <rect x="46" y="76" width="22" height="6" rx="3" fill="#FD5201" />
      <g transform="translate(112 46)">
        <circle r="24" fill="#FBC8A9" />
        <path d="M0 0V-24A24 24 0 0 1 20.8 12z" fill="#FD5201" />
        <path d="M0 0L20.8 12A24 24 0 0 1 -20.8 12z" fill="#FF8A4C" />
        <circle r="9" fill="#FEFEFD" />
      </g>
    </svg>
  );
}

/** Low-contrast campus skyline strip for the bottom of the hero. */
export function CampusSkyline({ className }: ArtProps) {
  return (
    <svg viewBox="0 0 1440 120" preserveAspectRatio="xMidYMax slice" className={className} aria-hidden>
      <g fill="#FBC8A9" opacity=".55">
        <rect x="40" y="62" width="120" height="58" />
        <rect x="170" y="40" width="70" height="80" />
        <path d="M250 120V58l50-26 50 26v62z" />
        <rect x="380" y="70" width="140" height="50" />
        <rect x="560" y="30" width="34" height="90" />
        <path d="M552 30l25-22 25 22z" />
        <rect x="620" y="56" width="180" height="64" />
        <path d="M660 56a50 34 0 0 1 100 0z" />
        <rect x="830" y="44" width="90" height="76" />
        <rect x="940" y="66" width="130" height="54" />
        <path d="M1090 120V50l40-20 40 20v70z" />
        <rect x="1200" y="58" width="110" height="62" />
        <rect x="1330" y="76" width="90" height="44" />
      </g>
      <g fill="#FEFEFD" opacity=".9">
        {[60, 90, 120, 190, 215, 400, 430, 460, 490, 640, 670, 700, 730, 760, 850, 880, 960, 990, 1020, 1220, 1250, 1280].map((x, i) => (
          <rect key={i} x={x} y={i % 2 ? 84 : 98} width="12" height="10" rx="1.5" />
        ))}
        <circle cx="577" cy="52" r="8" />
      </g>
      <g fill="#FD5201" opacity=".18">
        <circle cx="352" cy="96" r="16" /><circle cx="812" cy="92" r="20" /><circle cx="1182" cy="98" r="14" />
      </g>
      <rect y="116" width="1440" height="4" fill="#FBC8A9" />
    </svg>
  );
}

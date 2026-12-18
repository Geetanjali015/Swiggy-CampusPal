import { useRef, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { ArrowLeft, ArrowRight, ChevronDown } from "lucide-react";
import { cx } from "@/lib/format";

/**
 * Food categories for the "Order your favourite food" rail. Photos are the
 * same Unsplash images the demo catalogue already uses; `query` is what the
 * category page searches for (demo catalogue or Swiggy, per the source tab).
 */
export interface FoodCategory {
  key: string;
  label: string;
  query: string;
  photo: string;
  blurb: string;
}

export const FOOD_CATEGORIES: FoodCategory[] = [
  { key: "biryani", label: "Biryani", query: "biryani", photo: "photo-1563379091339-03b21ab4a4f8", blurb: "Fragrant, slow-cooked biryanis from restaurants around you." },
  { key: "pizza", label: "Pizza", query: "pizza", photo: "photo-1565299624946-b28f40a0ae38", blurb: "Explore delicious pizzas from restaurants around you." },
  { key: "burgers", label: "Burgers", query: "burger", photo: "photo-1568901346375-23c9450c58cd", blurb: "Juicy burgers and loaded sides for the whole squad." },
  { key: "dosa", label: "Dosa", query: "dosa", photo: "photo-1668236543090-82eba5ee5976", blurb: "Crisp dosas with chutney and sambar, made fresh." },
  { key: "south-indian", label: "South Indian", query: "south indian", photo: "photo-1630383249896-424e482df921", blurb: "Dosas, filter coffee and South Indian favourites near you." },
  { key: "momos", label: "Momos", query: "momos", photo: "photo-1534422298391-e4f8c172dddb", blurb: "Steamed, fried and tandoori momos for every craving." },
  { key: "chinese", label: "Chinese", query: "chinese", photo: "photo-1585032226651-759b368d7246", blurb: "Noodles, fried rice and Indo-Chinese classics." },
  { key: "rolls", label: "Rolls", query: "roll", photo: "photo-1626777552726-4a6b54c97e46", blurb: "Kathi rolls and wraps that travel well." },
  { key: "north-indian", label: "North Indian", query: "north indian", photo: "photo-1610192244261-3f33de3f55e4", blurb: "Curries, breads and rich North Indian meals." },
  { key: "thali", label: "Thali", query: "thali", photo: "photo-1546833999-b9f581a1996d", blurb: "Complete meals on one plate, great value for students." },
  { key: "pasta", label: "Pasta", query: "pasta", photo: "photo-1529042410759-befb1204b468", blurb: "Comforting pastas from restaurants around you." },
  { key: "fried-rice", label: "Fried Rice", query: "fried rice", photo: "photo-1512058564366-18510be2db19", blurb: "Wok-tossed fried rice, quick and filling." },
  { key: "desserts", label: "Desserts", query: "desserts", photo: "photo-1563805042-7684c019e1cb", blurb: "Cakes, cookies and sweet treats to share." },
  { key: "coffee", label: "Coffee", query: "coffee", photo: "photo-1461023058943-07fcbe16d735", blurb: "Filter coffee, cold coffee and late-night cafe picks." },
];

export function categoryPhoto(photo: string, size = 288) {
  return `https://images.unsplash.com/${photo}?auto=format&fit=crop&w=${size}&h=${size}&q=70`;
}

export function findCategory(key: string | null): FoodCategory | null {
  return FOOD_CATEGORIES.find((c) => c.key === key) ?? null;
}

/** Horizontally scrolling row with Swiggy-style round arrow buttons in the header. */
export function Rail({ title, action, children }: { title: ReactNode; action?: ReactNode; children: ReactNode }) {
  const track = useRef<HTMLDivElement>(null);
  const move = (dir: 1 | -1) => {
    const el = track.current;
    if (!el) return;
    el.scrollBy({ left: dir * Math.max(240, el.clientWidth * 0.8), behavior: "smooth" });
  };
  const arrow = "flex h-9 w-9 items-center justify-center rounded-full bg-cp-light text-cp-ink transition hover:bg-cp-blush hover:text-cp-orange focus-visible:outline-2 focus-visible:outline-cp-orange";
  return (
    <section>
      <div className="mb-5 flex items-center justify-between gap-4">
        <h2 className="font-display text-2xl font-extrabold tracking-tight text-cp-ink sm:text-[26px]">{title}</h2>
        <div className="flex items-center gap-2">
          {action}
          <div className="hidden gap-2 sm:flex">
            <button type="button" className={arrow} onClick={() => move(-1)} aria-label="Scroll left"><ArrowLeft className="h-4 w-4" /></button>
            <button type="button" className={arrow} onClick={() => move(1)} aria-label="Scroll right"><ArrowRight className="h-4 w-4" /></button>
          </div>
        </div>
      </div>
      <div ref={track} className="no-scrollbar -mx-4 flex snap-x gap-4 overflow-x-auto scroll-smooth px-4 pb-2 sm:gap-6">
        {children}
      </div>
    </section>
  );
}

export function FoodCategoryRail({ title = "Order your favourite food", linkFor }: { title?: string; linkFor: (c: FoodCategory) => string }) {
  return (
    <Rail title={title}>
      {FOOD_CATEGORIES.map((c) => (
        <Link key={c.key} to={linkFor(c)} className="group flex w-24 shrink-0 snap-start flex-col items-center gap-2.5 rounded-2xl focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-cp-orange sm:w-32">
          <span className="block h-24 w-24 overflow-hidden rounded-full bg-cp-cream sm:h-32 sm:w-32">
            <img
              src={categoryPhoto(c.photo)}
              alt=""
              width={128}
              height={128}
              loading="lazy"
              decoding="async"
              className="h-full w-full object-cover transition duration-300 group-hover:scale-105"
            />
          </span>
          <span className="text-center text-[15px] font-medium text-cp-ink group-hover:text-cp-orange">{c.label}</span>
        </Link>
      ))}
    </Rail>
  );
}

/** Rounded filter pill. */
export function Pill({ active, onClick, children, icon }: { active?: boolean; onClick: () => void; children: ReactNode; icon?: ReactNode }) {
  return (
    <button
      type="button"
      aria-pressed={active}
      onClick={onClick}
      className={cx(
        "inline-flex h-10 shrink-0 items-center gap-1.5 whitespace-nowrap rounded-full border px-4 text-sm font-medium shadow-[0_1px_4px_rgba(40,44,63,0.06)] transition focus-visible:outline-2 focus-visible:outline-cp-orange",
        active ? "border-cp-orange bg-cp-cream text-cp-orange" : "border-cp-border bg-cp-white text-cp-ink hover:border-cp-peach",
      )}
    >
      {icon}
      {children}
    </button>
  );
}

/** A native <select> dressed as a pill, so it works inside scrolling rows. */
export function SelectPill<T extends string>({
  value, onChange, options, label, placeholder,
}: { value: T; onChange: (v: T) => void; options: { value: T; label: string }[]; label: string; placeholder: string }) {
  const active = !!value;
  return (
    <span className="relative inline-flex shrink-0">
      <select
        aria-label={label}
        value={value}
        onChange={(e) => onChange(e.target.value as T)}
        className={cx(
          "h-10 cursor-pointer appearance-none rounded-full border pl-4 pr-9 text-sm font-medium shadow-[0_1px_4px_rgba(40,44,63,0.06)] outline-none transition focus-visible:outline-2 focus-visible:outline-cp-orange",
          active ? "border-cp-orange bg-cp-cream text-cp-orange" : "border-cp-border bg-cp-white text-cp-ink hover:border-cp-peach",
        )}
      >
        <option value="">{placeholder}</option>
        {options.map((o) => (
          <option key={o.value} value={o.value}>{o.label}</option>
        ))}
      </select>
      <ChevronDown className={cx("pointer-events-none absolute right-3 top-1/2 h-4 w-4 -translate-y-1/2", active ? "text-cp-orange" : "text-cp-muted")} />
    </span>
  );
}

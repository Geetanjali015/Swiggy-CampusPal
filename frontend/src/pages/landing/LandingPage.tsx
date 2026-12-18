import { useEffect, useRef, useState, type ReactNode } from "react";
import {
  ArrowRight,
  Calculator,
  Check,
  Lock,
  Menu,
  PackageCheck,
  Receipt,
  Scale,
  ShoppingCart,
  Store,
  Users,
  Utensils,
  Wallet,
  X,
  Handshake,
  ListChecks,
} from "lucide-react";
import "@fontsource-variable/outfit";
import "@fontsource-variable/inter";
import "./landing.css";
import { useAuth } from "@/store/auth";
import { useAuthEntry } from "@/components/AuthDrawer";
import { BoxStack, Biryani, Burger, CampusSkyline, Drink, FoodBox, Fries, Pizza, SharedPizza, SplitBill } from "./FoodArt";
import { ValuesTrail } from "./ValuesTrail";

const REPO_URL = "https://github.com/Moukthika6706/Swiggy-CampusBite";

function prefersReducedMotion() {
  return typeof window !== "undefined" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

function scrollToId(id: string) {
  if (id === "top") {
    window.scrollTo({ top: 0, behavior: prefersReducedMotion() ? "auto" : "smooth" });
    return;
  }
  document.getElementById(id)?.scrollIntoView({ behavior: prefersReducedMotion() ? "auto" : "smooth", block: "start" });
}

/* ------------------------------------------------------------------ brand */

function CamPalMark({ className = "h-9 w-9" }: { className?: string }) {
  return (
    <span className={`flex shrink-0 items-center justify-center rounded-xl bg-cp-orange text-cp-white ${className}`}>
      <svg viewBox="0 0 64 64" className="h-[62%] w-[62%]" fill="currentColor" aria-hidden>
        <path d="M14 34a18 18 0 0 0 36 0z" />
        <circle cx="25" cy="20" r="5" />
        <circle cx="40" cy="18" r="4" />
      </svg>
    </span>
  );
}

function CamPalLogo({ onClick, light = false }: { onClick?: () => void; light?: boolean }) {
  const content = (
    <>
      <CamPalMark />
      <span className={`cp-display text-[22px] font-extrabold tracking-tight ${light ? "text-cp-white" : "text-cp-ink"}`}>
        Cam<span className={light ? "text-cp-white" : "text-cp-orange"}>Pal</span>
      </span>
    </>
  );
  if (!onClick) return <span className="flex items-center gap-2.5">{content}</span>;
  return (
    <button type="button" onClick={onClick} className="flex items-center gap-2.5 rounded-xl focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-cp-orange" aria-label="CamPal home">
      {content}
    </button>
  );
}

/* --------------------------------------------------------------- helpers */

function useReveal(root: React.RefObject<HTMLElement | null>) {
  useEffect(() => {
    const el = root.current;
    if (!el) return;
    const items = Array.from(el.querySelectorAll<HTMLElement>(".cp-reveal"));
    if (prefersReducedMotion() || !("IntersectionObserver" in window)) {
      items.forEach((i) => i.classList.add("is-visible"));
      return;
    }
    const io = new IntersectionObserver(
      (entries) =>
        entries.forEach((e) => {
          if (e.isIntersecting) {
            e.target.classList.add("is-visible");
            io.unobserve(e.target);
          }
        }),
      { threshold: 0.15, rootMargin: "0px 0px -40px 0px" },
    );
    items.forEach((i) => io.observe(i));
    return () => io.disconnect();
  }, [root]);
}

function SectionHeading({ eyebrow, title, children, center = true }: { eyebrow: string; title: ReactNode; children?: ReactNode; center?: boolean }) {
  return (
    <div className={`cp-reveal ${center ? "mx-auto max-w-2xl text-center" : ""}`}>
      <p className="text-xs font-bold uppercase tracking-[0.18em] text-cp-orange">{eyebrow}</p>
      <h2 className="mt-3 text-[32px] font-extrabold leading-[1.1] tracking-tight text-cp-ink sm:text-[40px] lg:text-[46px]">{title}</h2>
      {children && <p className="mt-4 text-base leading-relaxed text-cp-muted sm:text-lg">{children}</p>}
    </div>
  );
}

const btnBase =
  "inline-flex items-center justify-center gap-2 rounded-xl px-5 py-3 text-[15px] font-semibold transition duration-200 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-cp-orange";
const btnOrange = `${btnBase} bg-cp-orange text-cp-white shadow-[0_8px_20px_rgba(253,82,1,0.25)] hover:-translate-y-0.5 hover:bg-[#e94b00]`;
const btnDark = `${btnBase} bg-cp-ink text-cp-white hover:bg-black`;
const btnOutline = `${btnBase} border border-cp-border bg-cp-white text-cp-ink hover:border-cp-orange hover:text-cp-orange`;

/* -------------------------------------------------------------------- nav */

const NAV: { label: string; target: string; spy?: string }[] = [
  { label: "Home", target: "top", spy: "top" },
  { label: "How It Works", target: "how-it-works", spy: "how-it-works" },
  { label: "Features", target: "features", spy: "features" },
  { label: "About Us", target: "founders", spy: "founders" },
  { label: "Our Team", target: "team" },
];

function NavBar({ elevated, active }: { elevated: boolean; active: string }) {
  const entry = useAuthEntry();
  const signedIn = !!useAuth((s) => s.token);
  const [open, setOpen] = useState(false);
  const go = (id: string) => {
    if (!open) return scrollToId(id);
    // The open mobile menu is in the page flow; let it collapse before
    // measuring where to scroll, or the jump overshoots by its height.
    setOpen(false);
    requestAnimationFrame(() => requestAnimationFrame(() => scrollToId(id)));
  };

  return (
    <header className={`sticky top-0 z-40 bg-cp-white transition-shadow duration-300 ${elevated ? "shadow-[0_6px_24px_rgba(40,44,63,0.08)]" : ""}`}>
      <nav className="mx-auto flex h-[72px] max-w-6xl items-center gap-6 px-4 sm:px-6" aria-label="Main">
        <CamPalLogo onClick={() => go("top")} />
        <ul className="ml-auto hidden items-center gap-1 lg:flex">
          {NAV.map((n) => (
            <li key={n.label}>
              <button
                type="button"
                onClick={() => go(n.target)}
                aria-current={n.spy && active === n.spy ? "true" : undefined}
                className={`relative rounded-lg px-3 py-2 text-[15px] font-medium transition hover:text-cp-orange focus-visible:outline-2 focus-visible:outline-cp-orange ${
                  n.spy && active === n.spy ? "text-cp-orange" : "text-cp-ink"
                }`}
              >
                {n.label}
                <span
                  className={`absolute inset-x-3 -bottom-0.5 h-0.5 rounded-full bg-cp-orange transition-transform duration-300 ${n.spy && active === n.spy ? "scale-x-100" : "scale-x-0"}`}
                />
              </button>
            </li>
          ))}
        </ul>
        <div className="ml-auto hidden items-center gap-3 lg:ml-4 lg:flex">
          {signedIn ? (
            <button type="button" className={btnOrange} onClick={() => entry("login")}>
              Open CamPal <ArrowRight className="h-4 w-4" />
            </button>
          ) : (
            <>
              <button type="button" className={btnDark} onClick={() => entry("login")}>Sign In</button>
              <button type="button" className={btnOrange} onClick={() => entry("signup")}>Get Started</button>
            </>
          )}
        </div>
        <button
          type="button"
          className="ml-auto flex h-11 w-11 items-center justify-center rounded-xl text-cp-ink hover:bg-black/5 focus-visible:outline-2 focus-visible:outline-cp-orange lg:hidden"
          aria-label={open ? "Close menu" : "Open menu"}
          aria-expanded={open}
          aria-controls="cp-mobile-menu"
          onClick={() => setOpen((o) => !o)}
        >
          {open ? <X className="h-6 w-6" /> : <Menu className="h-6 w-6" />}
        </button>
      </nav>
      {open && (
        <div id="cp-mobile-menu" className="border-t border-cp-border bg-cp-white px-4 pb-6 pt-2 shadow-[0_12px_24px_rgba(40,44,63,0.08)] lg:hidden">
          <ul className="flex flex-col">
            {NAV.map((n) => (
              <li key={n.label}>
                <button type="button" onClick={() => go(n.target)} className="w-full rounded-lg px-2 py-3 text-left text-base font-medium text-cp-ink hover:text-cp-orange">
                  {n.label}
                </button>
              </li>
            ))}
          </ul>
          <div className="mt-3 grid grid-cols-2 gap-3">
            {signedIn ? (
              <button type="button" className={`${btnOrange} col-span-2`} onClick={() => entry("login")}>Open CamPal</button>
            ) : (
              <>
                <button type="button" className={btnDark} onClick={() => { setOpen(false); entry("login"); }}>Sign In</button>
                <button type="button" className={btnOrange} onClick={() => { setOpen(false); entry("signup"); }}>Get Started</button>
              </>
            )}
          </div>
        </div>
      )}
    </header>
  );
}

/* ------------------------------------------------------------------- hero */

const HERO_CARDS = [
  { title: "Squad Orders", text: "Bring your entire crew together.", highlight: "Order together", icon: Users, Art: BoxStack, target: "feature-squads" },
  { title: "Shared Cart", text: "Everyone gets what they want.", highlight: "Your choice matters", icon: ShoppingCart, Art: SharedPizza, target: "feature-cart" },
  { title: "Fair Splits", text: "Every rupee accounted for.", highlight: "Split to the paisa", icon: Calculator, Art: SplitBill, target: "feature-bill" },
];

function Hero({ heroRef }: { heroRef: React.RefObject<HTMLElement | null> }) {
  const entry = useAuthEntry();
  return (
    <section id="top" ref={heroRef} className="relative overflow-hidden bg-cp-cream">
      {/* Decorative food around the edges, clear of the headline. */}
      <div aria-hidden className="pointer-events-none absolute inset-0 hidden md:block">
        <Pizza className="cp-float absolute -left-14 top-10 w-32 lg:-left-10 lg:w-40 xl:left-4 xl:w-48" />
        <Burger className="cp-float-slow absolute left-6 top-[250px] hidden w-24 lg:block xl:left-24 xl:w-28" />
        <Drink className="cp-float absolute left-[34px] top-[400px] hidden w-14 [--cp-rot:-8deg] xl:block xl:left-40" />
        <Biryani className="cp-float-slow absolute -right-14 top-8 w-36 lg:-right-8 lg:w-44 xl:right-4 xl:w-52" />
        <Fries className="cp-float absolute right-8 top-[250px] hidden w-20 [--cp-rot:8deg] lg:block xl:right-28 xl:w-24" />
        <FoodBox className="cp-float-slow absolute right-[40px] top-[390px] hidden w-16 xl:block xl:right-44" />
      </div>

      <div className="relative mx-auto max-w-6xl px-4 pb-12 pt-14 text-center sm:px-6 sm:pt-20">
        <p className="inline-flex items-center gap-2 rounded-full border border-cp-peach bg-cp-white px-4 py-1.5 text-xs font-bold uppercase tracking-[0.16em] text-cp-ink">
          <span className="h-2 w-2 rounded-full bg-cp-orange" /> Made for campus communities
        </p>
        <h1 className="mx-auto mt-6 max-w-3xl text-[40px] font-extrabold leading-[1.05] tracking-tight text-cp-ink sm:text-5xl lg:text-[58px]">
          Good Food. Great Friends. <span className="text-cp-orange">One CamPal.</span>
        </h1>
        <p className="mx-auto mt-6 max-w-2xl text-base leading-relaxed text-cp-muted sm:text-lg">
          Bring your friends together, build one shared food cart, order your favourite food and split every rupee fairly. No confusion. No awkward calculations. Just good food and great company.
        </p>
        <div className="mt-8 flex flex-col items-center justify-center gap-3 sm:flex-row">
          <button type="button" className={`${btnOrange} w-full px-7 py-3.5 text-base sm:w-auto`} onClick={() => entry("signup", "/squads/new")}>
            Start Your Squad <ArrowRight className="h-4 w-4" />
          </button>
          <button type="button" className={`${btnOutline} w-full px-7 py-3.5 text-base sm:w-auto`} onClick={() => scrollToId("how-it-works")}>
            Discover CamPal
          </button>
        </div>
      </div>

      <div className="relative z-10 mx-auto grid max-w-6xl gap-5 px-4 pb-28 sm:px-6 md:grid-cols-3">
        {HERO_CARDS.map((c) => (
          <button
            key={c.title}
            type="button"
            onClick={() => scrollToId(c.target)}
            className="group flex flex-col rounded-3xl border border-[#F3DFCF] bg-cp-white p-6 text-left shadow-[0_2px_12px_rgba(40,44,63,0.05)] transition duration-300 hover:-translate-y-1.5 hover:shadow-[0_20px_40px_rgba(253,82,1,0.14)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-cp-orange"
          >
            <span className="flex items-center gap-2.5">
              <c.icon className="h-5 w-5 text-cp-orange" aria-hidden />
              <span className="cp-display text-[22px] font-extrabold uppercase tracking-tight text-cp-ink">{c.title}</span>
            </span>
            <span className="mt-1.5 text-[15px] text-cp-muted">{c.text}</span>
            <span className="mt-3 text-xs font-bold uppercase tracking-[0.14em] text-cp-orange">{c.highlight}</span>
            <span className="mt-2 flex items-end justify-between">
              <span className="flex h-10 w-10 items-center justify-center rounded-full bg-cp-orange text-cp-white transition group-hover:translate-x-1">
                <ArrowRight className="h-5 w-5" aria-hidden />
              </span>
              <c.Art className="h-24 w-32 transition-transform duration-500 group-hover:-translate-y-1.5 group-hover:-rotate-3" />
            </span>
          </button>
        ))}
      </div>

      <CampusSkyline className="pointer-events-none absolute bottom-0 left-0 h-24 w-full" />
    </section>
  );
}

function BrandStrip() {
  const items = ["Bring your crew", "Share your cravings", "Split fairly"];
  return (
    <div className="bg-cp-orange">
      <ul className="mx-auto flex max-w-6xl flex-col items-center justify-center gap-3 px-4 py-6 sm:flex-row sm:gap-0 sm:py-7">
        {items.map((t, i) => (
          <li key={t} className={`cp-display px-6 text-center text-base font-bold uppercase tracking-[0.14em] text-cp-white sm:text-lg lg:px-12 lg:text-xl ${i > 0 ? "sm:border-l sm:border-cp-white/50" : ""}`}>
            {t}
          </li>
        ))}
      </ul>
    </div>
  );
}

/* ------------------------------------------------------------ how it works */

const STEPS = [
  { title: "Create your squad", text: "Start a squad and invite your friends using a link, QR code or six-letter code.", icon: Users },
  { title: "Build your cart", text: "Everyone adds their own favourites. Share dishes and agree on the exact version together.", icon: ShoppingCart },
  { title: "Split it fairly", text: "Get an accurate breakdown of each person's share, including taxes, fees and discounts.", icon: Calculator },
  { title: "Order and settle", text: "The organizer places one order through Swiggy. Everyone tracks the order and settles their share.", icon: PackageCheck },
];

function HowItWorks() {
  return (
    <section id="how-it-works" className="scroll-mt-16 bg-cp-white py-20 sm:py-28">
      <div className="mx-auto max-w-6xl px-4 sm:px-6">
        <SectionHeading eyebrow="How it works" title="From cravings to checkout, together.">
          Group food ordering shouldn't be complicated. CamPal makes it easy for everyone to decide, order and settle up.
        </SectionHeading>
        <ol className="relative mt-16 grid gap-10 lg:grid-cols-4 lg:gap-8">
          <span aria-hidden className="absolute bottom-8 left-8 top-8 w-0.5 bg-cp-peach lg:hidden" />
          <span aria-hidden className="absolute left-[12.5%] right-[12.5%] top-8 hidden h-0.5 bg-cp-peach lg:block" />
          {STEPS.map((s, i) => (
            <li key={s.title} className="cp-reveal relative flex gap-5 lg:block lg:text-center" style={{ ["--cp-delay" as string]: `${i * 120}ms` }}>
              <span className="relative z-10 flex h-16 w-16 shrink-0 items-center justify-center rounded-full border-2 border-cp-orange bg-cp-white text-cp-orange lg:mx-auto">
                <s.icon className="h-7 w-7" aria-hidden />
                <span className="absolute -right-1 -top-1 flex h-6 w-6 items-center justify-center rounded-full bg-cp-orange text-xs font-bold text-cp-white">{i + 1}</span>
              </span>
              <div className="pt-1 lg:pt-0">
                <p className="text-xs font-bold uppercase tracking-[0.16em] text-cp-orange lg:mt-6">Step {i + 1}</p>
                <h3 className="mt-1 text-xl font-bold uppercase tracking-tight text-cp-ink">{s.title}</h3>
                <p className="mt-2 text-[15px] leading-relaxed text-cp-muted">{s.text}</p>
              </div>
            </li>
          ))}
        </ol>
      </div>
    </section>
  );
}

/* --------------------------------------------------------------- features */

const FEATURES = [
  { id: "feature-squads", title: "Private squads", icon: Users, points: ["Create private groups.", "Invite friends through links, QR codes and codes.", "Set ordering and joining deadlines.", "Organizer and member roles."] },
  { id: "feature-cart", title: "Collaborative cart", icon: ShoppingCart, points: ["Members edit their own food items.", "Collaborative shared cart.", "Cart locking.", "Immutable cart snapshots."] },
  { id: "feature-rooms", title: "Shared item rooms", icon: Utensils, points: ["Participants express preferences.", "Propose exact dish configurations.", "Equal, percentage or portion-based splits.", "Explicit confirmation from all participants."] },
  { id: "feature-bill", title: "Fair bill allocation", icon: Calculator, points: ["Integer-paise calculations.", "Deterministic rounding.", "Transparent tax and fee allocation.", "Proportional discounts.", "Exact total reconciliation."] },
  { id: "feature-swiggy", title: "Real Swiggy ordering", icon: Store, points: ["Official Swiggy Food MCP integration.", "Live restaurant catalogue.", "Real ordering through the organizer's Swiggy account.", "Transparent actual-bill reconciliation."] },
  { id: "feature-settle", title: "Settlement tracking", icon: Wallet, points: ["Individual payment status.", "Member payment confirmation.", "Organizer verification.", "Settlement history."] },
];

function Features() {
  return (
    <section id="features" className="scroll-mt-16 bg-cp-cream py-20 sm:py-28">
      <div className="mx-auto max-w-6xl px-4 sm:px-6">
        <SectionHeading eyebrow="Features" title="Everything your food squad needs.">
          From the first invitation to the final settlement, everything is in one place.
        </SectionHeading>
        <div className="mt-14 grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
          {FEATURES.map((f, i) => (
            <article
              key={f.id}
              id={f.id}
              className="cp-reveal scroll-mt-28 rounded-3xl border border-cp-border bg-cp-white p-7 shadow-[0_2px_10px_rgba(40,44,63,0.04)] transition duration-300 hover:-translate-y-1 hover:border-cp-peach hover:shadow-[0_16px_36px_rgba(40,44,63,0.08)]"
              style={{ ["--cp-delay" as string]: `${(i % 3) * 100}ms` }}
            >
              <span className="flex h-12 w-12 items-center justify-center rounded-2xl bg-cp-blush text-cp-orange">
                <f.icon className="h-6 w-6" aria-hidden />
              </span>
              <h3 className="mt-5 text-2xl font-bold tracking-tight text-cp-ink">{f.title}</h3>
              <ul className="mt-4 space-y-2.5">
                {f.points.map((p) => (
                  <li key={p} className="flex gap-2.5 text-[15px] leading-snug text-cp-muted">
                    <Check className="mt-0.5 h-4 w-4 shrink-0 text-cp-orange" aria-hidden /> {p}
                  </li>
                ))}
              </ul>
            </article>
          ))}
        </div>
      </div>
    </section>
  );
}

/* --------------------------------------------------------------- founders */

const FOUNDERS = [
  { name: "Moukthika", src: "/images/moukthika.png" },
  { name: "Geetanjali", src: "/images/geetanjali.png" },
];

function Founders() {
  const entry = useAuthEntry();
  return (
    <section id="founders" className="scroll-mt-16 bg-cp-white py-20 sm:py-28">
      <div className="mx-auto grid max-w-6xl items-center gap-14 px-4 sm:px-6 lg:grid-cols-2 lg:gap-20">
        <div id="team" className="cp-reveal scroll-mt-24">
          <div className="rounded-[32px] bg-cp-cream px-6 pb-24 pt-10 sm:px-10">
            <div className="flex justify-center gap-8 sm:gap-14">
              {FOUNDERS.map((f) => (
                <figure key={f.name} className="flex flex-col items-center">
                  <img
                    src={f.src}
                    alt={`Photograph of ${f.name}`}
                    width={176}
                    height={176}
                    loading="lazy"
                    decoding="async"
                    className="h-36 w-36 rounded-full border-[3px] border-cp-orange bg-cp-white object-cover sm:h-44 sm:w-44"
                  />
                  <figcaption className="cp-display mt-4 text-xl font-bold text-cp-ink">{f.name}</figcaption>
                </figure>
              ))}
            </div>
            <p className="mt-4 text-center text-sm font-semibold text-cp-muted sm:text-[15px]">From SRM Institute of Science and Technology</p>
          </div>
          <figure className="relative z-10 mx-4 -mt-16 rounded-3xl bg-cp-orange p-7 text-cp-white shadow-[0_20px_44px_rgba(253,82,1,0.28)] sm:mx-10 sm:p-8">
            <div className="flex gap-4">
              <span aria-hidden className="w-1 shrink-0 rounded-full bg-cp-white/90" />
              <div>
                <blockquote className="cp-display text-xl font-semibold leading-snug sm:text-2xl">
                  “We experienced the problem. So we decided to build the solution.”
                </blockquote>
                <figcaption className="mt-3 text-sm font-semibold text-cp-white/85">— Moukthika &amp; Geetanjali</figcaption>
              </div>
            </div>
          </figure>
        </div>

        <div className="cp-reveal" style={{ ["--cp-delay" as string]: "120ms" }}>
          <p className="text-sm font-bold text-cp-orange">Get to know the people behind CamPal.</p>
          <h2 className="mt-3 text-[32px] font-extrabold leading-[1.1] tracking-tight text-cp-ink sm:text-[40px] lg:text-[46px]">
            Two final-year B.Tech students from SRM Institute of Science and Technology. One problem worth solving.
          </h2>
          <div className="mt-6 space-y-4 text-base leading-relaxed text-cp-muted sm:text-[17px]">
            <p>We know what college food ordering looks like because we've lived it.</p>
            <p>
              As final-year students, we've experienced the everyday struggle of coordinating food orders with friends — endless discussions about what to eat, different preferences, complicated group orders and the inevitable confusion over who owes what.
            </p>
            <p>What should be a simple plan among friends often becomes an unnecessarily complicated process.</p>
            <p>We saw an opportunity to make it better.</p>
            <p>
              That's why we built CamPal — a collaborative food-ordering platform designed around how students actually eat, share and order together.
            </p>
            <p>
              From bringing your squad together to making sure every rupee is accounted for, we're making group food ordering simpler, fairer and more enjoyable.
            </p>
          </div>
          <p className="cp-display mt-6 border-l-4 border-cp-orange pl-4 text-xl font-bold text-cp-ink sm:text-2xl">
            We experienced the problem. We built the solution.
          </p>
          <div className="mt-8 flex flex-wrap gap-3">
            <button type="button" className={btnDark} onClick={() => scrollToId("values")}>Our Story</button>
            <button type="button" className={btnOrange} onClick={() => entry("signup")}>
              Explore CamPal <ArrowRight className="h-4 w-4" />
            </button>
          </div>
        </div>
      </div>
    </section>
  );
}

/* ------------------------------------------------------- swiggy showcase */

const INTEGRATION = [
  { title: "Live restaurant discovery", text: "Explore restaurants and menus using the official Swiggy Food integration.", icon: Store },
  { title: "One real group order", text: "The organizer places one order through their own connected Swiggy account.", icon: ListChecks },
  { title: "Transparent checkout", text: "Review Swiggy's actual bill, understand every difference and approve the final allocation.", icon: Receipt },
];

function SwiggyShowcase() {
  return (
    <section id="swiggy" className="scroll-mt-16 bg-cp-cream py-20 sm:py-28">
      <div className="mx-auto grid max-w-6xl items-center gap-14 px-4 sm:px-6 lg:grid-cols-2 lg:gap-16">
        <div>
          <SectionHeading eyebrow="Swiggy integration" title="Your favourite food. One seamless order." center={false}>
            CamPal brings your squad together and connects with Swiggy to turn one collaborative cart into one real food order.
          </SectionHeading>
          <ul className="mt-10 space-y-6">
            {INTEGRATION.map((f, i) => (
              <li key={f.title} className="cp-reveal flex gap-4" style={{ ["--cp-delay" as string]: `${i * 100}ms` }}>
                <span className="flex h-12 w-12 shrink-0 items-center justify-center rounded-2xl bg-cp-orange text-cp-white">
                  <f.icon className="h-6 w-6" aria-hidden />
                </span>
                <div>
                  <h3 className="text-lg font-bold uppercase tracking-wide text-cp-ink">{f.title}</h3>
                  <p className="mt-1 text-[15px] leading-relaxed text-cp-muted">{f.text}</p>
                </div>
              </li>
            ))}
          </ul>
        </div>

        <div className="cp-reveal">
          <div className="rounded-[32px] border border-cp-border bg-cp-white p-8 shadow-[0_24px_60px_rgba(40,44,63,0.08)] sm:p-10">
            <div className="flex items-center justify-between gap-3">
              <div className="flex flex-col items-center gap-3">
                <CamPalMark className="h-20 w-20 rounded-3xl sm:h-24 sm:w-24" />
                <span className="cp-display text-lg font-extrabold text-cp-ink">
                  Cam<span className="text-cp-orange">Pal</span>
                </span>
              </div>
              <svg viewBox="0 0 160 24" className="h-6 min-w-0 flex-1" preserveAspectRatio="none" aria-hidden>
                <line x1="4" y1="12" x2="148" y2="12" stroke="#FD5201" strokeWidth="2.5" className="cp-flow" />
                <path d="M146 5l10 7-10 7" fill="none" stroke="#FD5201" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" />
              </svg>
              <div className="flex flex-col items-center gap-3">
                <img src="/images/swiggylogo.png" alt="Swiggy logo" width={96} height={96} loading="lazy" decoding="async" className="h-20 w-20 sm:h-24 sm:w-24" />
                <span className="cp-display text-lg font-extrabold text-cp-ink">Swiggy</span>
              </div>
            </div>
            <p className="mt-8 text-center text-base font-semibold text-cp-ink">Live food ordering powered by Swiggy Food MCP.</p>
            <div className="mt-6 grid grid-cols-3 gap-2 text-center text-xs font-semibold text-cp-muted sm:text-sm">
              {[
                { t: "Squad cart", i: ShoppingCart },
                { t: "Swiggy checkout", i: Lock },
                { t: "Exact shares", i: Calculator },
              ].map(({ t, i: Icon }) => (
                <span key={t} className="flex flex-col items-center gap-2 rounded-2xl bg-cp-cream px-2 py-3">
                  <Icon className="h-5 w-5 text-cp-orange" aria-hidden /> {t}
                </span>
              ))}
            </div>
          </div>
          <p className="mt-5 text-center text-sm leading-relaxed text-cp-muted">
            CamPal is an independent collaborative ordering platform and is not owned or operated by Swiggy.
          </p>
        </div>
      </div>
    </section>
  );
}

/* ------------------------------------------------------------------ values */

const VALUES = [
  { title: "The Crew", subtitle: "Who We Are", icon: Users, text: "We believe food brings people closer. CamPal is built around friendships, campus communities and shared experiences." },
  { title: "The Choice", subtitle: "How We Decide", icon: Handshake, text: "Everyone gets a say. From individual food choices to shared dishes, decisions are made transparently and confirmed together." },
  { title: "The Fairness", subtitle: "What We Stand For", icon: Scale, text: "Every order deserves clarity. Our commitment is simple: transparent bills, accurate splits and no hidden surprises." },
];

function Values() {
  return (
    <section id="values" className="scroll-mt-16 bg-cp-white py-20 sm:py-28">
      <div className="mx-auto max-w-6xl px-4 sm:px-6">
        <SectionHeading eyebrow="Our values" title={<>Our values define Cam<span className="text-cp-orange">Pal</span>.</>}>
          Every great experience starts with people. We believe in giving everyone a voice, making decisions together and keeping things fair.
        </SectionHeading>
        <div className="mt-14 pb-6">
          <ValuesTrail
            cards={VALUES.map((v) => (
              <div key={v.title}>
                <span className="cp-value-icon flex h-12 w-12 items-center justify-center rounded-2xl bg-cp-blush text-cp-orange">
                  <v.icon className="h-6 w-6" aria-hidden />
                </span>
                <h3 className="mt-5 text-2xl font-extrabold uppercase tracking-tight text-cp-ink sm:text-[26px]">{v.title}</h3>
                <p className="mt-1 text-sm font-bold uppercase tracking-[0.14em] text-cp-orange">{v.subtitle}</p>
                <p className="mt-4 text-[15px] leading-relaxed text-cp-muted">{v.text}</p>
              </div>
            ))}
          />
        </div>
      </div>
    </section>
  );
}

/* --------------------------------------------------------------------- CTA */

function FinalCta() {
  const entry = useAuthEntry();
  const signedIn = !!useAuth((s) => s.token);
  return (
    <section id="get-started" className="relative overflow-hidden bg-cp-orange py-20 sm:py-24">
      <div aria-hidden className="pointer-events-none absolute inset-0 opacity-20">
        <Pizza className="absolute -left-10 -top-8 w-40 sm:w-52" />
        <Burger className="absolute -bottom-6 left-[12%] hidden w-28 md:block" />
        <Biryani className="absolute -right-8 -top-6 w-40 sm:w-52" />
        <Fries className="absolute -bottom-4 right-[14%] hidden w-24 md:block" />
      </div>
      <div className="relative mx-auto max-w-3xl px-4 text-center sm:px-6">
        <h2 className="text-[34px] font-extrabold leading-tight tracking-tight text-cp-white sm:text-5xl">Your next food plan starts here.</h2>
        <p className="mx-auto mt-4 max-w-xl text-base text-cp-white/90 sm:text-lg">
          Bring your friends together, create your squad and let CamPal handle the rest.
        </p>
        <button
          type="button"
          onClick={() => entry("signup", "/squads/new")}
          className={`${btnBase} mt-8 bg-cp-white px-8 py-4 text-base text-cp-orange shadow-[0_12px_28px_rgba(0,0,0,0.15)] hover:-translate-y-0.5 focus-visible:outline-cp-white`}
        >
          Start Ordering Together <ArrowRight className="h-4 w-4" />
        </button>
        <p className="mt-5 text-sm text-cp-white/90">
          {signedIn ? "You're signed in. " : "Already have an account? "}
          <button type="button" className="font-semibold text-cp-white underline underline-offset-4 hover:no-underline focus-visible:outline-2 focus-visible:outline-cp-white" onClick={() => entry("login")}>
            {signedIn ? "Open CamPal." : "Sign in."}
          </button>
        </p>
      </div>
    </section>
  );
}

/* ------------------------------------------------------------------ footer */

type InfoKey = "privacy" | "terms" | "contact";

const INFO: Record<InfoKey, { title: string; body: ReactNode }> = {
  privacy: {
    title: "Privacy at CamPal",
    body: (
      <ul className="list-disc space-y-2 pl-5">
        <li>CamPal stores your account details (name, email and campus) and the squads, carts, orders and settlement records you create.</li>
        <li>If you connect Swiggy, you sign in on Swiggy's own page. CamPal never sees your Swiggy password; the resulting tokens are stored encrypted on the CamPal server and are never sent to your browser.</li>
        <li>CamPal never stores card or UPI credentials and never moves money.</li>
      </ul>
    ),
  },
  terms: {
    title: "Terms of service",
    body: (
      <ul className="list-disc space-y-2 pl-5">
        <li>CamPal is an independent collaborative ordering platform and is not owned or operated by Swiggy.</li>
        <li>Demo mode uses a fictional catalogue. Demo checkouts are simulated and place no real order.</li>
        <li>In Swiggy mode, the organizer places one real order through their own Swiggy account, only after explicitly confirming it. Swiggy's terms apply to that order.</li>
        <li>CamPal calculates each member's share. Repayments to the organizer happen outside CamPal.</li>
      </ul>
    ),
  },
  contact: {
    title: "Contact",
    body: (
      <p>
        CamPal is built by Moukthika and Geetanjali. Reach us through the project's{" "}
        <a className="font-semibold text-cp-orange underline underline-offset-2" href={REPO_URL} target="_blank" rel="noreferrer">
          GitHub repository
        </a>
        .
      </p>
    ),
  },
};

function InfoDialog({ which, onClose }: { which: InfoKey; onClose: () => void }) {
  const closeRef = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    const prev = document.activeElement as HTMLElement | null;
    closeRef.current?.focus();
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("keydown", onKey);
      prev?.focus();
    };
  }, [onClose]);
  const info = INFO[which];
  return (
    <div className="fixed inset-0 z-50 flex items-end justify-center p-4 sm:items-center" role="dialog" aria-modal="true" aria-labelledby="cp-info-title">
      <div className="absolute inset-0 bg-[rgba(0,0,0,0.55)]" onClick={onClose} aria-hidden />
      <div className="relative w-full max-w-lg rounded-3xl bg-cp-white p-7 text-[15px] leading-relaxed text-cp-muted shadow-2xl">
        <div className="flex items-start justify-between gap-4">
          <h2 id="cp-info-title" className="text-2xl font-bold text-cp-ink">{info.title}</h2>
          <button ref={closeRef} type="button" onClick={onClose} className="rounded-full p-1.5 text-cp-ink hover:bg-black/5 focus-visible:outline-2 focus-visible:outline-cp-orange" aria-label="Close">
            <X className="h-5 w-5" />
          </button>
        </div>
        <div className="mt-4">{info.body}</div>
        {which !== "contact" && <p className="mt-5 text-xs">This is a plain-language summary of how CamPal works today, not a full legal document.</p>}
      </div>
    </div>
  );
}

function Footer() {
  const entry = useAuthEntry();
  const [info, setInfo] = useState<InfoKey | null>(null);
  const link = "text-[15px] text-cp-muted transition hover:text-cp-orange focus-visible:outline-2 focus-visible:outline-cp-orange rounded";
  return (
    <footer className="border-t border-cp-border bg-cp-white">
      <div className="mx-auto grid max-w-6xl gap-10 px-4 py-14 sm:px-6 md:grid-cols-[1.6fr_1fr_1fr]">
        <div>
          <CamPalLogo onClick={() => scrollToId("top")} />
          <p className="cp-display mt-4 text-lg font-semibold text-cp-ink">Your Campus. Your Pals. Your Plates.</p>
          <p className="mt-2 max-w-sm text-[15px] leading-relaxed text-cp-muted">
            CamPal helps campus friends build one shared cart, agree on shared dishes, place one order and split the bill to the paisa.
          </p>
        </div>
        <nav aria-label="Footer">
          <p className="text-xs font-bold uppercase tracking-[0.16em] text-cp-ink">Explore</p>
          <ul className="mt-4 space-y-3">
            {NAV.map((n) => (
              <li key={n.label}>
                <button type="button" className={link} onClick={() => scrollToId(n.target)}>{n.label}</button>
              </li>
            ))}
          </ul>
        </nav>
        <div>
          <p className="text-xs font-bold uppercase tracking-[0.16em] text-cp-ink">Account</p>
          <ul className="mt-4 space-y-3">
            <li><button type="button" className={link} onClick={() => entry("login")}>Sign In</button></li>
            <li><button type="button" className={link} onClick={() => entry("signup")}>Create Account</button></li>
            <li><button type="button" className={link} onClick={() => setInfo("privacy")}>Privacy Policy</button></li>
            <li><button type="button" className={link} onClick={() => setInfo("terms")}>Terms of Service</button></li>
            <li><button type="button" className={link} onClick={() => setInfo("contact")}>Contact</button></li>
          </ul>
        </div>
      </div>
      <div className="border-t border-cp-border">
        <div className="mx-auto flex max-w-6xl flex-col gap-2 px-4 py-6 text-sm text-cp-muted sm:px-6 md:flex-row md:items-center md:justify-between">
          <p>© 2026 CamPal. All rights reserved.</p>
          <p className="max-w-xl md:text-right">
            CamPal is an independent collaborative ordering platform. Live food ordering is powered by the official Swiggy Food integration.
          </p>
        </div>
      </div>
      {info && <InfoDialog which={info} onClose={() => setInfo(null)} />}
    </footer>
  );
}

/* -------------------------------------------------------------------- page */

export default function LandingPage() {
  const root = useRef<HTMLDivElement>(null);
  const hero = useRef<HTMLElement>(null);
  const [elevated, setElevated] = useState(false);
  const [active, setActive] = useState("top");
  useReveal(root);

  useEffect(() => {
    document.title = "CamPal — Your Campus. Your Pals. Your Plates.";
  }, []);

  // Shadow under the nav once the hero has scrolled away.
  useEffect(() => {
    const el = hero.current;
    if (!el) return;
    const io = new IntersectionObserver(([e]) => setElevated(!e.isIntersecting), { rootMargin: "-72px 0px 0px 0px" });
    io.observe(el);
    return () => io.disconnect();
  }, []);

  // Highlight the nav item for the section in view.
  useEffect(() => {
    const ids = ["top", "how-it-works", "features", "founders", "swiggy", "values", "get-started"];
    const els = ids.map((id) => document.getElementById(id)).filter(Boolean) as HTMLElement[];
    const io = new IntersectionObserver(
      (entries) => {
        const visible = entries.filter((e) => e.isIntersecting).sort((a, b) => b.intersectionRatio - a.intersectionRatio);
        if (visible[0]) setActive(visible[0].target.id);
      },
      { rootMargin: "-35% 0px -55% 0px" },
    );
    els.forEach((e) => io.observe(e));
    return () => io.disconnect();
  }, []);

  return (
    <div ref={root} className="cp-landing min-h-screen overflow-x-clip">
      <a href="#how-it-works" className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-50 focus:rounded-lg focus:bg-cp-ink focus:px-4 focus:py-2 focus:text-cp-white">
        Skip to content
      </a>
      <NavBar elevated={elevated} active={active} />
      <main>
        <Hero heroRef={hero} />
        <BrandStrip />
        <HowItWorks />
        <Features />
        <Founders />
        <SwiggyShowcase />
        <Values />
        <FinalCta />
      </main>
      <Footer />
    </div>
  );
}

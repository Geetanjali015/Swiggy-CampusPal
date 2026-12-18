import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { X } from "lucide-react";
import { useAuth } from "@/store/auth";
import { useAuthDrawer } from "@/store/authDrawer";

const FOCUSABLE = 'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

/**
 * Right-side slide-in container. It only frames whatever auth page is
 * rendered inside it; the pages themselves are unchanged.
 */
export function AuthDrawer({ children }: { children: ReactNode }) {
  const navigate = useNavigate();
  const panel = useRef<HTMLDivElement>(null);
  const [shown, setShown] = useState(false);
  const closing = useRef(false);

  const close = useCallback(() => {
    if (closing.current) return;
    closing.current = true;
    const { background, returnFocus, clear } = useAuthDrawer.getState();
    setShown(false);
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    window.setTimeout(() => {
      // Navigate first: leaving the auth route makes useAuthDrawerSync clear the
      // drawer. Clearing first would briefly render the full-page login and
      // remount the page underneath.
      if (background) navigate(background.pathname + background.search + background.hash, { replace: true });
      else clear();
      // Wait for the page behind to drop `inert`, or focus() is ignored.
      window.setTimeout(() => returnFocus?.isConnected && returnFocus.focus({ preventScroll: true }), 80);
    }, reduce ? 0 : 260);
  }, [navigate]);

  // Slide in after the first paint; lock page scroll while open.
  useEffect(() => {
    const raf = requestAnimationFrame(() => setShown(true));
    const prev = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const t = window.setTimeout(() => {
      const first = panel.current?.querySelector<HTMLElement>("input, select, textarea");
      (first ?? panel.current)?.focus({ preventScroll: true });
    }, 60);
    return () => {
      cancelAnimationFrame(raf);
      window.clearTimeout(t);
      document.body.style.overflow = prev;
    };
  }, []);

  // Escape closes; Tab stays inside the drawer.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.preventDefault();
        close();
        return;
      }
      if (e.key !== "Tab" || !panel.current) return;
      const items = Array.from(panel.current.querySelectorAll<HTMLElement>(FOCUSABLE)).filter((el) => el.offsetParent !== null);
      if (items.length === 0) return;
      const first = items[0];
      const last = items[items.length - 1];
      if (e.shiftKey && (document.activeElement === first || document.activeElement === panel.current)) {
        e.preventDefault();
        last.focus();
      } else if (!e.shiftKey && document.activeElement === last) {
        e.preventDefault();
        first.focus();
      }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [close]);

  return (
    <div className="fixed inset-0 z-[60]" role="dialog" aria-modal="true" aria-label="Sign in to CamPal">
      <div
        className={`absolute inset-0 bg-[rgba(0,0,0,0.55)] transition-opacity duration-300 motion-reduce:transition-none ${shown ? "opacity-100" : "opacity-0"}`}
        onClick={close}
        aria-hidden
      />
      <div
        ref={panel}
        tabIndex={-1}
        className={`absolute right-0 top-0 h-full w-full overflow-y-auto bg-white shadow-[-16px_0_40px_rgba(0,0,0,0.18)] outline-none transition-transform duration-300 ease-out motion-reduce:transition-none md:max-[1199px]:w-[60vw] min-[1200px]:w-[40vw] ${shown ? "translate-x-0" : "translate-x-full"}`}
      >
        <div className="sticky top-0 z-10 flex h-14 items-center bg-brand-50 px-3">
          <button
            type="button"
            onClick={close}
            className="flex h-10 w-10 items-center justify-center rounded-full text-ink transition hover:bg-black/5 focus-visible:outline-2 focus-visible:outline-brand"
            aria-label="Close sign-in panel"
          >
            <X className="h-6 w-6" />
          </button>
        </div>
        {children}
      </div>
    </div>
  );
}

/**
 * Keeps the drawer's background in sync with navigation: once the drawer has
 * shown an auth route, leaving the auth routes (signed in, browser back, the
 * logo link) closes it.
 */
export function useAuthDrawerSync() {
  const location = useLocation();
  const background = useAuthDrawer((s) => s.background);
  const clear = useAuthDrawer((s) => s.clear);
  const seenAuth = useRef(false);
  const onAuthPath = ["/login", "/signup", "/forgot-password"].includes(location.pathname);
  useEffect(() => {
    if (!background) {
      seenAuth.current = false;
      return;
    }
    if (onAuthPath) seenAuth.current = true;
    else if (seenAuth.current) {
      seenAuth.current = false;
      clear();
    }
  }, [background, onAuthPath, clear]);
  return { background: background && onAuthPath ? background : null, location };
}

/**
 * Homepage entry points. Signed-out visitors get the drawer; signed-in users
 * go straight into the app.
 */
export function useAuthEntry() {
  const token = useAuth((s) => s.token);
  const navigate = useNavigate();
  const location = useLocation();
  const open = useAuthDrawer((s) => s.open);
  return useCallback(
    (mode: "login" | "signup", appPath = "/") => {
      if (token) {
        navigate(appPath);
        return;
      }
      open(location, document.activeElement instanceof HTMLElement ? document.activeElement : null);
      navigate(mode === "login" ? "/login" : "/signup");
    },
    [token, navigate, location, open],
  );
}

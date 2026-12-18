import { create } from "zustand";
import type { Location } from "react-router-dom";

/**
 * The sign-in drawer is a presentation layer over the existing /login,
 * /signup and /forgot-password routes. While it is open, the page the user
 * came from (`background`) keeps rendering underneath, and the auth route
 * renders inside the drawer. Opening the same URLs directly still shows the
 * full-page versions.
 */
interface AuthDrawerState {
  background: Location | null;
  returnFocus: HTMLElement | null;
  open: (background: Location, returnFocus: HTMLElement | null) => void;
  clear: () => void;
}

export const useAuthDrawer = create<AuthDrawerState>()((set) => ({
  background: null,
  returnFocus: null,
  open: (background, returnFocus) => set({ background, returnFocus }),
  clear: () => set({ background: null, returnFocus: null }),
}));

export const DRAWER_AUTH_PATHS = ["/login", "/signup", "/forgot-password"];

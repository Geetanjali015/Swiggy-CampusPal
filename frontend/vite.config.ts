import { defineConfig, loadEnv } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
import { fileURLToPath } from "node:url";

// The dev server proxies /api and /ws to the FastAPI backend, so the browser
// only ever talks to one origin and no Swiggy token ever reaches the frontend.
export default defineConfig(({ mode }) => {
  // Where the dev proxy sends /api and /ws (docker compose sets this to http://api:8000).
  const target = loadEnv(mode, process.cwd(), "").DEV_PROXY_TARGET || "http://localhost:8000";
  return {
  plugins: [react(), tailwindcss()],
  resolve: { alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) } },
  server: {
    port: 5173,
    proxy: {
      "/api": { target, changeOrigin: false },
      "/ws": { target: target.replace(/^http/, "ws"), ws: true },
    },
  },
  };
});

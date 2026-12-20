/**
 * Frontend server (DESIGN_DECISIONS 4.2): the browser only ever talks to this
 * origin; `/api/...` is forwarded to the FastAPI service, so session cookies
 * stay first-party.
 *
 * In Docker the app is built and served by `vite preview` (static files, no
 * inline scripts), so a strict Content-Security-Policy applies to the pages
 * (2.2): scripts and styles only from this origin, nothing inline.
 */
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

const API_TARGET = process.env.API_TARGET ?? "http://localhost:8000";

const proxy = {
  "/api": {
    target: API_TARGET,
    changeOrigin: false,
    rewrite: (path: string) => path.replace(/^\/api/, ""),
  },
};

const pageSecurityHeaders = {
  "Content-Security-Policy":
    "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; " +
    "connect-src 'self'; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'",
  "X-Content-Type-Options": "nosniff",
  "X-Frame-Options": "DENY",
  "Referrer-Policy": "no-referrer",
  "Cache-Control": "no-store",
};

export default defineConfig({
  plugins: [react()],
  server: { port: 5173, host: true, proxy },
  preview: { port: 5173, host: true, proxy, headers: pageSecurityHeaders },
});

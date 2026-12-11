import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  output: "standalone",
  poweredByHeader: false,
  // Keep the dev-only badge off the sidebar's calendar list.
  devIndicators: { position: "bottom-right" },
  // Docker on Windows/macOS bind mounts don't deliver file events: poll instead (set in docker-compose).
  ...(process.env.WATCHPACK_POLLING === "true" ? { watchOptions: { pollIntervalMs: 1000 } } : {}),
  // Dev only: keep compiled routes in memory instead of disposing them after a minute idle.
  // Re-compiling a disposed route rewrites its chunks, and a browser fetching them at that
  // moment can receive a truncated file ("SyntaxError: Invalid or unexpected token").
  onDemandEntries: { maxInactiveAge: 60 * 60 * 1000, pagesBufferLength: 50 },
  cacheComponents: true,
  partialPrefetching: true,
  experimental: {
    // The dashboard is rendered client-side behind an auth gate (tokens live in memory), so its
    // segments are intentionally not prerendered. Only validate segments that opt in via `instant`.
    instantInsights: { validationLevel: "manual-warning" },
  },
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;

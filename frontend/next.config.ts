import path from "node:path";
import type { NextConfig } from "next";

// FastAPI (backend/app/main.py) runs the pipeline; the browser only ever talks to this app,
// which forwards /api and /static (KaTeX assets) to it. Rewrite targets are fixed at build time.
const API_URL = process.env.API_URL ?? "http://127.0.0.1:8000";

const nextConfig: NextConfig = {
  cacheComponents: true,
  partialPrefetching: true,
  // Gzip buffers the job event stream (SSE) proxied from FastAPI; responses here are small.
  compress: false,
  async rewrites() {
    return [
      { source: "/api/:path*", destination: `${API_URL}/api/:path*` },
      { source: "/static/:path*", destination: `${API_URL}/static/:path*` },
    ];
  },
  turbopack: {
    root: path.join(__dirname),
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;

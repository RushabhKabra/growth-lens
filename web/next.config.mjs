/** @type {import('next').NextConfig} */
const API_URL = process.env.API_URL || "http://127.0.0.1:8000";

const nextConfig = {
  // On a small server a report can take longer than the usual 30 seconds. Wait for it, instead of an error.
  experimental: { proxyTimeout: 120_000 },
  // The browser only talks to Next; Next forwards /api/* to FastAPI. No CORS to manage.
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${API_URL}/api/:path*` }];
  },
};

export default nextConfig;

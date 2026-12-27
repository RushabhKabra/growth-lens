/** @type {import('next').NextConfig} */
const API_URL = process.env.API_URL || "http://127.0.0.1:8000";

const nextConfig = {
  agentRules: false,                      // don't write an AGENTS.md each time the dev server starts
  experimental: {
    agentUpgrade: false,
    // On a small server a report can take longer than the usual 30 seconds. Wait for it, instead of an error.
    proxyTimeout: 120_000,
    // Next cuts a request off at 10 MB unless told otherwise. Leave room above the API's own limit, so the API answers.
    proxyClientMaxBodySize: (Number(process.env.GL_MAX_UPLOAD_MB || 25) + 5) * 1024 * 1024,
  },
  // The browser only talks to Next; Next forwards /api/* to FastAPI. No CORS to manage.
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${API_URL}/api/:path*` }];
  },
};

export default nextConfig;

import path from "node:path";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

/**
 * Unit tests only for what runs without a request: pure helpers and client components with the
 * real providers, their callbacks plain functions that record what they got. Pages, server actions,
 * route handlers, the session and the sign-in flow run against the compose stack with Resana Core in
 * Playwright (e2e/).
 */
export default defineConfig({
  plugins: [react()],
  resolve: { alias: { "@": path.resolve(import.meta.dirname, "src") } },
  test: {
    globals: true,
    projects: [
      {
        extends: true,
        test: {
          name: "client",
          environment: "jsdom",
          setupFiles: ["./vitest.setup.ts"],
          include: ["src/**/*.test.{ts,tsx}"],
          exclude: ["src/**/*.server.test.ts"],
          alias: { "server-only": path.resolve(import.meta.dirname, "vitest.server-only.ts") },
          // next-intl imports `next/server` without an extension, which Node's ESM loader refuses
          // and Next's bundler accepts: let Vite resolve it as Next would
          server: { deps: { inline: ["next-intl"] } },
        },
      },
      {
        extends: true,
        // server modules import `server-only`, which resolves to nothing under React's server
        // condition, and `next/navigation` resolves to its server entry, as in Next's server bundle
        ssr: { resolve: { conditions: ["react-server", "node", "import", "default"] } },
        resolve: { alias: { "next/navigation": "next/dist/api/navigation.react-server.js" } },
        test: {
          name: "server",
          environment: "node",
          include: ["src/**/*.server.test.ts"],
          server: { deps: { inline: ["server-only", "next-intl"] } },
        },
      },
    ],
    coverage: {
      provider: "v8",
      include: [
        "src/components/action-form.tsx",
        "src/components/fields.tsx",
        "src/components/form-dialog.tsx",
        "src/components/markdown.tsx",
        "src/components/status.tsx",
        "src/lib/actions.ts",
        "src/lib/dates.ts",
        "src/lib/format.ts",
        "src/lib/oidc.ts",
        "src/lib/roles.ts",
        "src/proxy.ts",
      ],
      thresholds: { lines: 80, functions: 80, statements: 80, branches: 70 },
    },
  },
});

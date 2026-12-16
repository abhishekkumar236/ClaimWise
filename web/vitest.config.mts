import { fileURLToPath } from "node:url";
import { defineConfig } from "vitest/config";

// Unit tests for code that needs no browser: the API client, the stream reader, word marking, form rules.
// Pages are checked in a real browser against the running API instead (see README).
export default defineConfig({
  resolve: {
    alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) }, // same "@/..." imports as tsconfig.json
  },
  test: {
    include: ["src/**/*.test.ts"],
    environment: "node",
  },
});

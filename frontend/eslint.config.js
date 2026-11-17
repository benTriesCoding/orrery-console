// ESLint: finds likely bugs in TypeScript/React code (NFR-MNT-01).
// Formatting (spaces, quotes, line length) is Prettier's job, so eslint-config-prettier
// at the end switches off every ESLint rule that would argue with Prettier.
import js from "@eslint/js";
import { defineConfig, globalIgnores } from "eslint/config";
import prettier from "eslint-config-prettier";
import reactHooks from "eslint-plugin-react-hooks";
import reactRefresh from "eslint-plugin-react-refresh";
import globals from "globals";
import tseslint from "typescript-eslint";

export default defineConfig([
  // Build output and generated code are never linted.
  globalIgnores([
    "dist/",
    "coverage/",
    "src/api/schema.d.ts",
    "playwright-report/",
    "test-results/",
    "e2e/.data/",
    "dist-long/",
  ]),

  // Browser code: JavaScript + TypeScript recommended rules, React hooks rules,
  // and the rule that keeps hot reload working (files export components only).
  {
    files: ["src/**/*.{ts,tsx}"],
    extends: [
      js.configs.recommended,
      tseslint.configs.recommended,
      reactHooks.configs.flat["recommended-latest"],
      reactRefresh.configs.vite,
    ],
    languageOptions: {
      ecmaVersion: 2022,
      globals: globals.browser,
    },
  },

  // Tests may export helpers next to components.
  {
    files: ["src/**/*.test.{ts,tsx}", "src/test/**"],
    rules: { "react-refresh/only-export-components": "off" },
  },

  // Files that run in Node: config files, scripts and the end-to-end tests (Playwright).
  {
    files: ["*.config.{js,ts}", "scripts/**/*.{js,mjs,ts}", "e2e/**/*.{mjs,ts}"],
    extends: [js.configs.recommended, tseslint.configs.recommended],
    languageOptions: {
      ecmaVersion: 2023,
      globals: globals.node,
    },
  },

  prettier,
]);

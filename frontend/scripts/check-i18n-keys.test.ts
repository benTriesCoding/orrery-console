// @vitest-environment node
// Runs scripts/check-i18n-keys.mjs on the real translations and on small broken examples,
// to prove it passes when the languages agree and fails on each kind of mistake.
import { spawnSync } from "node:child_process";
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { describe, expect, it } from "vitest";

const SCRIPT = fileURLToPath(new URL("./check-i18n-keys.mjs", import.meta.url));

function runCheck(args: string[]) {
  return spawnSync(process.execPath, [SCRIPT, ...args], { encoding: "utf8" });
}

/** Write {"en/common.json": {...}, ...} into a temporary folder and check it. */
function checkFiles(files: Record<string, unknown>) {
  const dir = mkdtempSync(path.join(tmpdir(), "i18n-check-"));
  try {
    for (const [name, content] of Object.entries(files)) {
      const file = path.join(dir, name);
      mkdirSync(path.dirname(file), { recursive: true });
      writeFileSync(file, typeof content === "string" ? content : JSON.stringify(content));
    }
    return runCheck([dir]);
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
}

describe("check-i18n-keys", () => {
  it("passes on the real translations", () => {
    const result = runCheck([]);
    expect(result.stderr).toBe("");
    expect(result.status).toBe(0);
    expect(result.stdout).toMatch(/2 languages \(en, ko\), \d+ namespaces/); // grows with the app
  });

  it("passes when the languages agree", () => {
    const result = checkFiles({
      "en/common.json": { a: { b: "Hello {name}" } },
      "ko/common.json": { a: { b: "안녕하세요 {name}" } },
    });
    expect(result.status).toBe(0);
  });

  it("fails on a missing key", () => {
    const result = checkFiles({
      "en/common.json": { a: "A", b: "B" },
      "ko/common.json": { a: "에이" },
    });
    expect(result.status).toBe(1);
    expect(result.stderr).toContain('ko/common.json: missing key "b"');
  });

  it("fails on a missing namespace file", () => {
    const result = checkFiles({
      "en/common.json": { a: "A" },
      "en/shell.json": { b: "B" },
      "ko/common.json": { a: "에이" },
    });
    expect(result.status).toBe(1);
    expect(result.stderr).toContain("ko/shell.json: file is missing");
  });

  it("fails when a translation drops a variable", () => {
    const result = checkFiles({
      "en/common.json": { total: "{count, plural, one {# item} other {# items}}" },
      "ko/common.json": { total: "총 건수" },
    });
    expect(result.status).toBe(1);
    expect(result.stderr).toContain('common "total": variables differ');
  });

  it("fails on invalid ICU syntax and empty text", () => {
    const result = checkFiles({
      "en/common.json": { a: "{count, plural, one {x}}", b: "B" },
      "ko/common.json": { a: "{count, plural, other {x}}", b: " " },
    });
    expect(result.status).toBe(1);
    expect(result.stderr).toContain('en/common.json: "a" is not valid ICU syntax');
    expect(result.stderr).toContain('ko/common.json: "b" is empty');
  });
});

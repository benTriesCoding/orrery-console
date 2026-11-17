// Bundle size report and budget (PLAN 12.4, D-182). Run after `vite build`:
//   node scripts/check-bundle-size.mjs
// Prints every JavaScript and CSS file in dist/assets with its gzip size (what the browser
// downloads) and fails if a budget is exceeded, so the app cannot grow unnoticed. The
// entry file is the one index.html loads; the others load only when a page needs them
// (the rich-text editor, the statistics charts).
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { gzipSync } from "node:zlib";

const BUDGET_KB = {
  entry: 700, // the app as first loaded: 663 kB at Milestone 2
  css: 20,
  lazy: 200, // each file loaded later
};

const dist = "dist";
const html = readFileSync(join(dist, "index.html"), "utf-8");
const entry = /src="\/assets\/([^"]+\.js)"/.exec(html)?.[1];
const files = readdirSync(join(dist, "assets")).filter((name) => /\.(js|css)$/.test(name));

const rows = files
  .map((name) => {
    const raw = readFileSync(join(dist, "assets", name));
    const kind = name === entry ? "entry" : name.endsWith(".css") ? "css" : "lazy";
    return { name, kind, raw: raw.length / 1024, gzip: gzipSync(raw, { level: 9 }).length / 1024 };
  })
  .sort((a, b) => b.gzip - a.gzip);

const over = rows.filter((row) => row.gzip > BUDGET_KB[row.kind]);
console.log("Bundle (gzip / raw, budget):");
for (const row of rows) {
  const flag = row.gzip > BUDGET_KB[row.kind] ? "  OVER BUDGET" : "";
  console.log(
    `  ${row.gzip.toFixed(1).padStart(7)} kB / ${row.raw.toFixed(1).padStart(7)} kB` +
      `  (${row.kind} <= ${BUDGET_KB[row.kind]} kB)  ${row.name}${flag}`,
  );
}
const total = rows.reduce((sum, row) => sum + row.gzip, 0);
console.log(`  ${total.toFixed(1).padStart(7)} kB in total`);
if (over.length > 0) {
  console.error(`${over.length} file(s) over budget.`);
  process.exit(1);
}

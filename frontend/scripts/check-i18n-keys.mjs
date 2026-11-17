// Translation check (NFR-I18N-01/02): fails if the languages are out of step.
//
//     node scripts/check-i18n-keys.mjs [locales-folder]     (npm run i18n:check)
//
// For src/i18n/locales/<lang>/<namespace>.json it checks that
//   1. every language has the same namespace files,
//   2. every namespace has the same keys in every language,
//   3. every text is a non-empty string and valid ICU message syntax,
//   4. a key uses the same {variables} in every language (a translation that drops
//      {count} would otherwise show the wrong text silently).
// Exit code 0 = all good, 1 = problems (listed), 2 = the folder cannot be read.
import { readdirSync, readFileSync, statSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { IntlMessageFormat } from "intl-messageformat";

const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.resolve(process.argv[2] ?? path.join(here, "..", "src", "i18n", "locales"));

// Element types in an ICU message's syntax tree (from @formatjs/icu-messageformat-parser).
const ARGUMENT_TYPES = new Set([1, 2, 3, 4, 5, 6]); // argument, number, date, time, select, plural
const TAG_TYPE = 8;

/** Turn {"a": {"b": "x"}} into [["a.b", "x"]]; non-text leaves are reported. */
function flatten(value, prefix, out, problems, where) {
  for (const [key, child] of Object.entries(value)) {
    const fullKey = prefix ? `${prefix}.${key}` : key;
    if (typeof child === "string") {
      out.set(fullKey, child);
    } else if (child && typeof child === "object" && !Array.isArray(child)) {
      flatten(child, fullKey, out, problems, where);
    } else {
      problems.push(`${where}: "${fullKey}" must be text or a group of keys`);
    }
  }
  return out;
}

/** Names of the {variables} a parsed ICU message uses. */
function variablesOf(elements, names = new Set()) {
  for (const element of elements) {
    if (ARGUMENT_TYPES.has(element.type)) {
      names.add(element.value);
    }
    for (const option of Object.values(element.options ?? {})) {
      variablesOf(option.value, names);
    }
    if (element.type === TAG_TYPE) {
      variablesOf(element.children, names);
    }
  }
  return names;
}

function sameSet(a, b) {
  return a.size === b.size && [...a].every((item) => b.has(item));
}

function listJson(folder) {
  return readdirSync(folder)
    .filter((name) => name.endsWith(".json"))
    .map((name) => name.slice(0, -".json".length))
    .sort();
}

function main() {
  let languages;
  try {
    languages = readdirSync(root)
      .filter((name) => statSync(path.join(root, name)).isDirectory())
      .sort();
  } catch {
    console.error(`i18n check: cannot read ${root}`);
    return 2;
  }
  if (languages.length < 2) {
    console.error(`i18n check: expected at least 2 language folders in ${root}`);
    return 2;
  }

  const problems = [];
  const namespaces = [...new Set(languages.flatMap((lang) => listJson(path.join(root, lang))))];
  let keyCount = 0;

  for (const ns of namespaces) {
    const byLanguage = new Map();
    for (const lang of languages) {
      const file = path.join(root, lang, `${ns}.json`);
      const where = `${lang}/${ns}.json`;
      let parsed;
      try {
        parsed = JSON.parse(readFileSync(file, "utf8"));
      } catch (error) {
        problems.push(
          error.code === "ENOENT" ? `${where}: file is missing` : `${where}: invalid JSON`,
        );
        continue;
      }
      byLanguage.set(lang, flatten(parsed, "", new Map(), problems, where));
    }

    const allKeys = new Set([...byLanguage.values()].flatMap((messages) => [...messages.keys()]));
    keyCount += allKeys.size;
    for (const key of [...allKeys].sort()) {
      const variables = new Map();
      for (const [lang, messages] of byLanguage) {
        const where = `${lang}/${ns}.json`;
        const text = messages.get(key);
        if (text === undefined) {
          problems.push(`${where}: missing key "${key}"`);
          continue;
        }
        if (text.trim() === "") {
          problems.push(`${where}: "${key}" is empty`);
          continue;
        }
        try {
          variables.set(lang, variablesOf(new IntlMessageFormat(text, lang).getAst()));
        } catch (error) {
          problems.push(`${where}: "${key}" is not valid ICU syntax (${error.message})`);
        }
      }
      const [first, ...rest] = [...variables.entries()];
      for (const [lang, names] of rest) {
        if (first && !sameSet(first[1], names)) {
          problems.push(
            `${ns} "${key}": variables differ - ${first[0]} {${[...first[1]].join(", ")}}` +
              ` vs ${lang} {${[...names].join(", ")}}`,
          );
        }
      }
    }
  }

  if (problems.length > 0) {
    console.error(`i18n check FAILED (${problems.length} problem(s)):`);
    for (const problem of problems) {
      console.error(`  ${problem}`);
    }
    return 1;
  }
  console.log(
    `i18n check passed: ${languages.length} languages (${languages.join(", ")}), ` +
      `${namespaces.length} namespaces, ${keyCount} keys each.`,
  );
  return 0;
}

process.exitCode = main();

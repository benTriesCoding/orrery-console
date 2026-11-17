// Texts 40 % longer than written, to check the layout (NFR-I18N-10, PLAN 12.4): German or
// Indonesian labels are often that much longer than English. Only a build made with
// VITE_LONG_TEXTS=true uses it (`npm run e2e:checks` makes one); the normal app never does.
// Each text gets German-looking letters added at the end, after a space, so it can still
// wrap. Placeholders and ICU formats ({count, plural, ...}) are kept as they are.

const FILLER = "ÄöüßÖäÜëñ";

/** The visible length of a message: its text without ICU arguments in braces. */
function visibleLength(message: string): number {
  let depth = 0;
  let length = 0;
  for (const char of message) {
    if (char === "{") {
      depth += 1;
    } else if (char === "}") {
      depth = Math.max(0, depth - 1);
    } else if (depth === 0) {
      length += 1;
    }
  }
  return length;
}

/** One message made 40 % longer (rounded up); empty messages stay empty. */
export function lengthen(message: string): string {
  const extra = Math.ceil(visibleLength(message.trim()) * 0.4);
  if (extra === 0) {
    return message;
  }
  let filler = "";
  while (filler.length < extra) {
    filler += FILLER;
  }
  return `${message} ${filler.slice(0, extra)}`;
}

type Tree = { [key: string]: string | Tree };

/** Every message of a resource tree made longer; the keys stay the same. */
export function lengthenAll<T>(tree: T): T {
  const walk = (node: string | Tree): string | Tree =>
    typeof node === "string"
      ? lengthen(node)
      : Object.fromEntries(Object.entries(node).map(([key, value]) => [key, walk(value)]));
  return walk(tree as unknown as Tree) as unknown as T;
}

/**
 * Minimal repair of the legacy single-file dashboard.
 *
 * The three content arrays (modules, questions, projects) were authored with
 * double-escaped backslashes (`\\n`, `\\'`), which makes the inline <script>
 * throw a SyntaxError in every browser. This script collapses doubled
 * backslashes ONLY inside those three declarations; nothing else in the file is
 * touched. Verified with `node --check` on the extracted script.
 */
import { readFileSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, resolve } from "node:path";

const here = dirname(fileURLToPath(import.meta.url));
const file = resolve(here, "..", "SFD_Football_Data_Academy.html");
let html = readFileSync(file, "utf8");

const declarations = ["modules", "questions", "projects"];
let repaired = 0;

for (const name of declarations) {
  const re = new RegExp(`(const ${name}=\\[[\\s\\S]*?\\n\\];)`, "m");
  const match = html.match(re);
  if (!match) throw new Error(`Declaration ${name} not found`);
  const original = match[1];
  const fixed = original.replace(/\\\\/g, "\\");
  if (fixed !== original) {
    repaired += 1;
    html = html.replace(original, fixed);
  }
}

writeFileSync(file, html, "utf8");
console.log(`Repaired ${repaired} declaration(s) in ${file}`);

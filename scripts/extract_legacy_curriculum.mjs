/**
 * Extracts the hard-coded curriculum (modules, questions, projects) from the
 * legacy single-file frontend and writes it to a JSON seed file so the backend
 * can serve the exact same learning content without duplicating it by hand.
 *
 * Usage: node scripts/extract_legacy_curriculum.mjs
 */
import { readFileSync, writeFileSync, mkdirSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, resolve } from "node:path";
import vm from "node:vm";

const here = dirname(fileURLToPath(import.meta.url));
const root = resolve(here, "..");
const html = readFileSync(resolve(root, "SFD_Football_Data_Academy.html"), "utf8");

const scriptMatch = html.match(/<script>([\s\S]*)<\/script>/);
if (!scriptMatch) throw new Error("Inline <script> block not found in legacy HTML");

const source = scriptMatch[1];

// Evaluate only the declarative content arrays; trailing runtime code needs a DOM.
const modulesMatch = source.match(/const modules=\[[\s\S]*?\n\];/);
const questionsMatch = source.match(/const questions=\[[\s\S]*?\n\];/);
const projectsMatch = source.match(/const projects=\[[\s\S]*?\n\];/);
if (!modulesMatch || !questionsMatch || !projectsMatch) {
  throw new Error("Could not locate content arrays in legacy script");
}

// DEFECT IN LEGACY FILE: the content strings were written double-escaped
// (`\\\\n`, `\\\\'`), which makes the inline script a SyntaxError in a browser.
// Collapse every doubled backslash so the declarations parse and the code
// samples contain real newlines / quotes again.
const declarations = [modulesMatch[0], questionsMatch[0], projectsMatch[0]]
  .join("\n")
  .replace(/\\\\/g, "\\");
const sandbox = {};
vm.createContext(sandbox);
vm.runInContext(declarations + "\nthis.__out = { modules, questions, projects };", sandbox);
const { modules, questions, projects } = sandbox.__out;

const payload = {
  source: "SFD_Football_Data_Academy.html",
  extracted_at: new Date().toISOString(),
  programme: {
    slug: "sfd-football-data-bootcamp-4-week",
    title: "SFD Football Data Academy — 4-Week Intensive Bootcamp",
    tagline: "From football understanding to data capability",
    description:
      "A practical, four-week learning programme covering JSON, Python, data engineering, statistics, performance analysis, recruitment intelligence, tactical analysis and introductory machine learning. Every module connects technical skills to real football problems and the SFD Football Intelligence ecosystem.",
    duration_weeks: 4,
  },
  week_themes: {
    1: "Data foundations & JSON",
    2: "Python & data engineering",
    3: "Football analytics & recruitment",
    4: "Visualisation, ML & capstone",
  },
  modules,
  questions,
  projects,
};

const outDir = resolve(root, "backend", "app", "db", "seed_data");
mkdirSync(outDir, { recursive: true });
const outFile = resolve(outDir, "curriculum_bootcamp.json");
writeFileSync(outFile, JSON.stringify(payload, null, 2) + "\n", "utf8");
console.log(
  `Wrote ${outFile}: ${modules.length} lessons, ${questions.length} questions, ${projects.length} projects`
);

import { readFile, writeFile } from "node:fs/promises";

const template = await readFile(new URL("./legacy/template.html", import.meta.url), "utf8");
const controller = await readFile(new URL("./legacy/controller.js", import.meta.url), "utf8");
const marker = "<!-- MORNING_CONTROLLER -->";
if (template.split(marker).length !== 2) throw new Error("Controller marker must occur once");
const output = template.replace(marker, `<script>${controller}</script>`);
const destination = new URL(
  "../../dot_codex/skills/task-dispatch/references/morning.html",
  import.meta.url,
);
if (process.argv.includes("--check")) {
  if ((await readFile(destination, "utf8")) !== output) {
    throw new Error("morning.html is out of date");
  }
} else {
  await writeFile(destination, output);
}

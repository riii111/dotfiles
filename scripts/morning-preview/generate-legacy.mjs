import { readFile, writeFile } from "node:fs/promises";

const template = await readFile(new URL("./legacy/template.html", import.meta.url), "utf8");
const controller = await readFile(new URL("./legacy/controller.js", import.meta.url), "utf8");
const bridge = await readFile(new URL("./legacy/live-bridge.js", import.meta.url), "utf8");
const legacyCss = await readFile(new URL("./legacy/live.css", import.meta.url), "utf8");
const built = await readFile(new URL("./dist-live/live.html", import.meta.url), "utf8");
const script = built.match(/<script type="module"[^>]*>([\s\S]*?)<\/script>/)?.[1];
const css = built.match(/<style[^>]*>([\s\S]*?)<\/style>/)?.[1];
if (!script || !css) throw new Error("Live build is missing its inline script or style");
const shadowCss = css
  .replaceAll(":root:has([data-theme=dark])", ":host([data-theme=dark])")
  .replaceAll(":root", ":host")
  .replaceAll("body{", ":host{");
const marker = "<!-- MORNING_CONTROLLER -->";
if (template.split(marker).length !== 2) throw new Error("Controller marker must occur once");
const output = template
  .replace(marker, () => `<script>${controller}</script>`)
  .replace(
    "</html>",
    () =>
      `<style>${legacyCss}</style><div id="live-root"></div><template id="live-css"><style>${shadowCss}</style></template><script>${bridge}</script><script type="module">${script}</script></html>`,
  );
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

import path from "node:path";
import { fileURLToPath } from "node:url";
import frontmatter from "remark-frontmatter";
import gfm from "remark-gfm";
import validateLinks from "remark-validate-links";
import { visit } from "unist-util-visit";

const root = fileURLToPath(new URL("../../", import.meta.url));
const crewLinks = new Map([
  [
    "dot_codex/skills/task-session-launch/references/worker.md",
    new Map([["{worker_skill}", "../../task-worker/SKILL.md"]]),
  ],
  [
    "dot_codex/skills/task-review-cycle/references/reviewer.md",
    new Map([
      ["{review_skill}", "../../ai-code-review/SKILL.md"],
      ["{review_checklist}", "../SKILL.md"],
      // Crew selects the reply file at runtime, so validate the Cloud variant here.
      ["{reply_path}", "reply-Cloud.md"],
    ]),
  ],
]);

function resolveCrewLinks() {
  return (tree, file) => {
    const links = crewLinks.get(
      path.relative(root, path.resolve(file.cwd, file.path)),
    );
    if (!links) return;

    visit(tree, "link", (node) => {
      const [target] = node.url.split("#", 1);
      const destination = links.get(target);
      if (destination) node.url = destination + node.url.slice(target.length);
    });
  };
}

export default {
  plugins: [
    frontmatter,
    gfm,
    resolveCrewLinks,
    [
      validateLinks,
      {
        root,
        repository: false,
        // These destinations are placeholders in the repository's review templates.
        skipPathPatterns: [
          /\/dot_codex\/skills\/adr-review\/templates\/(?:直接リンク|検証済みの行URL|URL)$/u,
        ],
      },
    ],
  ],
};

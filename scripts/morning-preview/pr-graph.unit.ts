import assert from "node:assert/strict";
import { test } from "node:test";
import { prGraphRelations, type PrGraphEntry } from "./pr-graph.ts";

test("matches a unique branch and keeps explicit dependencies across repositories", () => {
  const branches = (base: string, head: string, repo = "a/repo") => ({
    baseRepository: repo,
    headRepository: repo,
    baseName: base,
    headName: head,
  });
  const entries: PrGraphEntry[] = [
    {
      url: "https://github.com/a/repo/pull/1",
      branches: branches("main", "first"),
      snapshot: { head: "a" },
    },
    {
      url: "https://github.com/b/repo/pull/1",
      branches: branches("main", "other", "b/repo"),
      snapshot: { head: "z" },
    },
    {
      url: "https://github.com/a/repo/pull/2",
      branches: branches("first", "second"),
      snapshot: { base: "a" },
      dependsOn: ["https://github.com/b/repo/pull/1", "https://github.com/a/repo/pull/1"],
    },
  ];
  const result = prGraphRelations(entries);
  assert.equal(result.parents.get(entries[2].url), entries[0].url);
  assert.equal(result.dependencies.length, 2);
  assert.equal(result.byUrl.size, 3);
  entries.push({ ...entries[0], url: "https://github.com/a/repo/pull/3" });
  assert.equal(prGraphRelations(entries).parents.has(entries[2].url), false);
});

test("reports cyclic branch relations without drawing them", () => {
  const entries: PrGraphEntry[] = [
    {
      url: "a",
      branches: { baseRepository: "r", headRepository: "r", baseName: "b", headName: "a" },
      snapshot: { base: "b", head: "a" },
    },
    {
      url: "b",
      branches: { baseRepository: "r", headRepository: "r", baseName: "a", headName: "b" },
      snapshot: { base: "a", head: "b" },
    },
  ];
  const result = prGraphRelations(entries);
  assert.deepEqual([...result.cyclic].sort(), ["a", "b"]);
  assert.equal(result.parents.size, 0);
});

import assert from "node:assert/strict";
import { test } from "node:test";
import { graphPositions } from "./graph-layout.ts";

test("positions arbitrary items, missing dependencies and cycles without overlaps", () => {
  const positions = graphPositions([
    { id: "a/repo#1", parents: ["b/repo#1"] },
    { id: "b/repo#1", parents: ["a/repo#1"] },
    { id: "no-pr", parents: ["missing"] },
    { id: "dependent", parents: ["no-pr", "b/repo#1"] },
    { id: "another-no-pr", parents: [] },
  ]);
  assert.equal(positions.size, 5);
  assert.equal(new Set([...positions.values()].map(String)).size, 5);
  assert.ok(positions.get("dependent")![1] > positions.get("no-pr")![1]);
  assert.deepEqual([...graphPositions([])], []);
});

test("lays out long chains without recursion", () => {
  const items = Array.from({ length: 10000 }, (_, id) => ({
    id,
    parents: id ? [id - 1] : [],
  }));
  const positions = graphPositions(items);
  assert.equal(positions.size, items.length);
  assert.ok(positions.get(9999)![1] > positions.get(0)![1]);
});

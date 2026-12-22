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

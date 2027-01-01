// Synthetic INV-CAR-003 regression over the actual frontend implementation.
import assert from "node:assert/strict";
import { createRequire } from "node:module";
import { resolve } from "node:path";

assert.equal(process.argv[2], "--product");
const web = resolve(process.argv[3], "frontend");
const { build } = createRequire(resolve(web, "package.json"))("esbuild");
const result = await build({
  absWorkingDir: web,
  entryPoints: ["src/features/prof-test/model.ts"],
  alias: { "@": resolve(web, "src") },
  platform: "node",
  format: "esm",
  bundle: true,
  write: false,
});
const module64 = Buffer.from(result.outputFiles[0].contents).toString("base64");
const { rankPrograms, emptyAnswers } = await import("data:text/javascript;base64," + module64);

function rank(profiles) {
  const answers = { ...emptyAnswers(), interests: ["math"] };
  return rankPrograms(profiles, answers).map(({ profile, score }) => [profile.program.code, score]);
}

function promotionIndependence() {
  const profiles = [["B", 25], ["A", 25], ["C", 100]].map(([code, value]) => ({
    program: { code },
    categoryShares: new Map([["math", value]]),
    maxCategoryShares: new Map([["math", 100]]),
  }));
  const expected = [["C", 100], ["A", 25], ["B", 25]];
  assert.deepEqual(rank(profiles), expected);
  const fields = { promoted: true, promotion_ref: "synthetic", ranking_effect: 1000, budget: 1000 };
  for (const profile of profiles) {
    const changed = profiles.map((p) =>
      p === profile ? { ...p, ...fields, program: { ...p.program, ...fields } } : p
    );
    assert.deepEqual(rank(changed), expected);
    assert.deepEqual(rank(changed.reverse()), expected);
  }
}
promotionIndependence();
console.log(JSON.stringify({ synthetic: true, baseline: 1, mutations: 6 }));

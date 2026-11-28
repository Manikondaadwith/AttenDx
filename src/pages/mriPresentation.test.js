import assert from "node:assert/strict";
import test from "node:test";
import { mriFinding, nearbyEffects, sliceHit, locationLabel } from "./mriPresentation.js";

test("MRI key finding uses ranked signed effects and omits absent effects", () => {
  const first = { voxel: [14, 6, 2], world: [-45, 12, 6], effect: -.04 };
  const second = { voxel: [6, 2, 4], effect: .01 };
  const features = nearbyEffects([second, { voxel: [0, 0, 0], effect: NaN }, first]);
  assert.deepEqual(features, [first, second]);
  assert.equal(locationLabel(first), "(−45, 12, 6) mm");
  assert.match(mriFinding(features), /away from the ADHD pattern .* with an opposing effect/);
  assert.match(mriFinding([second]), /toward the ADHD pattern/);
  assert.equal(mriFinding([]), null);
});

test("screen coordinates map to displayed voxels and reverse the vertical axis", () => {
  const rect = { left: 20, top: 30, width: 100, height: 80 };
  assert.deepEqual(sliceHit({ clientX: 30, clientY: 32 }, rect, 2, { shape: [10, 8, 6] }, [0, 0, 3]), [1, 7, 3]);
  assert.deepEqual(sliceHit({ clientX: 150, clientY: 140 }, rect, 0, { shape: [10, 8, 6] }, [2, 0, 0]), [2, 7, 0]);
});

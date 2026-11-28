import assert from "node:assert/strict";
import test from "node:test";
import { AMOEBA_STATES, interpolateAmoebaState, renderAmoebaMesh } from "./amoebaGeometry.js";

function paint(state, detail, time) {
  const lines = [];
  const ctx = {
    clearRect() {}, beginPath() {},
    moveTo(...point) { this.start = point; },
    lineTo(...point) { this.end = point; },
    stroke() { lines.push([this.start, this.end, this.globalAlpha, this.strokeStyle]); },
  };
  renderAmoebaMesh(ctx, AMOEBA_STATES[state], time, detail);
  return { lines, width: ctx.lineWidth };
}

test("the supplied strand densities, strokes and depth ordering are retained", () => {
  const full = paint("idle", "full", 0);
  const compact = paint("idle", "compact", 0);
  assert.equal(full.lines.length, 17 * 96);
  assert.equal(compact.lines.length, 8 * 96);
  assert.equal(full.width, 1.22);
  assert.equal(compact.width, 1.95);
  assert.deepEqual(full, paint("idle", "full", 25));
  assert.ok(full.lines.every((line, index) => index === 0 || line[2] >= full.lines[index - 1][2]));
});

test("thinking and responding deform the surface and settle back to the same idle geometry", () => {
  const idle = paint("idle", "compact", 0);
  assert.notDeepEqual(idle, paint("thinking", "compact", 0));
  assert.notDeepEqual(paint("responding", "compact", 0), paint("responding", "compact", 1));
  const target = AMOEBA_STATES.complete;
  let values = AMOEBA_STATES.responding;
  for (let index = 0; index < 100; index += 1) values = interpolateAmoebaState(values, target, 16);
  assert.deepEqual(values, AMOEBA_STATES.idle);
});

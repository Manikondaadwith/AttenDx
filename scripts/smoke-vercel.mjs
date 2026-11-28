// Read-only check of the deployed frontend, gateway and access boundaries.
import assert from "node:assert/strict";
import { gzipSync } from "node:zlib";

const site = "https://atten-dx.vercel.app";
const routes = new Map([
  ["/", 200],
  ["/api/health", 200],
  ["/api/gateway-check", 200],
  ["/api/attendx-gateway?route=auth%2Fsession", 401],
  ["/api/assessment?route=%2Fapi%2Freports", 401],
  ["/api/amoeba?op=history", 401],
]);

async function checkedFetch(path, status) {
  const response = await fetch(new URL(path, site), {
    redirect: "error",
    signal: AbortSignal.timeout(15000),
  });
  assert.equal(response.status, status, path);
  return response;
}

for (const [path, status] of routes) {
  const start = performance.now();
  const response = await checkedFetch(path, status);
  const body = await response.text();
  console.log(`${status} ${Math.round(performance.now() - start)} ms ${path}`);
  if (path === "/api/gateway-check") {
    const health = JSON.parse(body);
    assert.equal(health.gateway, "PASS");
    assert.equal(health.turso, "PASS");
    assert.equal(health.uploads_enabled, true);
    assert.equal(health.report_worker_enabled, true);
  }
  if (path === "/") {
    const entryAssets = [...body.matchAll(/(?:href|src)="(\/assets\/[^"]+\.(?:js|css))"/g)];
    assert.ok(entryAssets.length, "Frontend entry assets missing");
    for (const [, asset] of entryAssets) {
      const bundle = await checkedFetch(asset, 200);
      const bytes = Buffer.from(await bundle.arrayBuffer());
      console.log(`${asset} ${bytes.length} bytes, ${gzipSync(bytes).length} bytes gzip`);
    }
  }
}

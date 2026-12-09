import test from "node:test";
import assert from "node:assert/strict";
import { classify, makeAssessmentHandler } from "../api/assessment.js";

const path = "/api/auth/assessment-email-preference";
const env = { ATTENDX_HF_TOKEN: "hf_fixture", ATTENDX_GATEWAY_SECRET: "b".repeat(64) };

function respond() {
  return {
    headers: {},
    setHeader(key, value) { this.headers[key] = value; },
    status(code) { this.code = code; return this; },
    json(value) { this.value = value; return this; },
    end() { return this; },
  };
}

test("email preference gateway limits methods, query, origin and session", async () => {
  assert.equal(classify("GET", path).limit, 0);
  assert.equal(classify("PUT", path).limit, 1024);
  assert.equal(classify("POST", path), null);
  assert.equal(classify("GET", path + "?owner=other"), null);
  const url = "/api/assessment?route=" + encodeURIComponent(path);
  const headers = {
    origin: "https://atten-dx.vercel.app",
    authorization: "Bearer fixture-only",
    "content-type": "application/json",
  };
  let calls = 0;
  const handler = makeAssessmentHandler(async (upstream, options) => {
    calls += 1;
    assert(upstream.endsWith(path));
    assert.equal(options.headers.Authorization, "Bearer hf_fixture");
    assert.equal(options.headers["X-Attendx-Session"], "Bearer fixture-only");
    if (options.method === "PUT") assert.deepEqual(JSON.parse(options.body), { enabled: false });
    return new Response(JSON.stringify({ enabled: false }), { headers: { "content-type": "application/json" } });
  }, env);
  for (const [req, expected] of [
    [{ url, headers, method: "GET" }, 200],
    [{ url, headers, method: "PUT", body: { enabled: false } }, 200],
    [{ url, method: "PUT", headers: { ...headers, authorization: "" } }, 401],
    [{ url, method: "PUT", headers: { ...headers, origin: "https://untrusted.invalid" } }, 403],
    [{ url, method: "PUT", headers: { ...headers, "content-type": "text/plain" } }, 415],
    [{ url, method: "PUT", headers, body: { enabled: "x".repeat(1024) } }, 413],
  ]) {
    const res = respond();
    await handler(req, res);
    assert.equal(res.code, expected);
    assert.equal(res.headers["Cache-Control"], "no-store");
  }
  assert.equal(calls, 2);
});

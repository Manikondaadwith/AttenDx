import assert from "node:assert/strict";
import test from "node:test";
import { classify } from "../../api/assessment.js";
import { getLinkedReportPdf, reportLinkTarget, reportPdfPath } from "./reportLinks.js";

test("email view and download links preserve report kind and exact cognitive attempt", () => {
  const data = [
    ["?analysis-report=r-1", {page:"Analysis", id:"r-1", kind:"multimodal", attemptId:null}],
    ["?analysis-report=r-1&download=pdf", {page:"Report PDF", id:"r-1", kind:"multimodal", attemptId:null}],
    ["?cognitive-report=s-1", {page:"Cognitive report", id:"s-1", kind:"cognitive", attemptId:null}],
    ["?cognitive-report=s-1&attempt=a-1", {page:"Cognitive report", id:"s-1", kind:"cognitive", attemptId:"a-1"}],
    ["?cognitive-report=s-1&attempt=a-1&download=pdf", {page:"Report PDF", id:"s-1", kind:"cognitive", attemptId:"a-1"}],
  ];
  for (const [query, target] of data) assert.deepEqual(reportLinkTarget(query), target);
  assert.equal(reportLinkTarget("?workspace=history"), null);
  assert.equal(reportPdfPath("cognitive","s-1","a-1"), "/api/assessment-sessions/s-1/cognitive-pdf?attempt=a-1");
  assert.equal(reportPdfPath("multimodal","r-1"), "/api/reports/r-1/pdf");
});

test("invalid report links do not fall through to another route", () => {
  for (const link of ["?analysis-report=r&analysis-report=s", "?analysis-report=r&cognitive-report=s",
    "?analysis-report=%2F..", "?cognitive-report=s&attempt=x&attempt=y",
    "?analysis-report=r&attempt=a", "?analysis-report=r&download=other"]) {
    assert.equal(reportLinkTarget(link).page, "Report link unavailable");
  }
  assert.throws(() => reportPdfPath("cognitive","s","../anything"));
});

test("Vercel forwards attempt and preview only on the corresponding protected paths", () => {
  for (const path of [
    "/api/assessment-sessions/s1?attempt=a",
    "/api/assessment-sessions/s1/cognitive-pdf?attempt=a&preview=true",
    "/api/reports/r1/pdf?preview=true",
    "/api/reports/r1/pdf",
  ]) assert.equal(classify("GET", path)?.u.href.endsWith(path), true);
  for (const path of [
    "/api/reports/r1/pdf?attempt=a", "/api/reports/r1/pdf?preview=false",
    "/api/reports/r1?preview=true", "/api/assessment-sessions/s1?preview=true",
    "/api/assessment-sessions/s1/cognitive-pdf?attempt=a&attempt=b",
    "/api/assessment-sessions/s1/cognitive-pdf?token=aa",
  ]) assert.equal(classify("GET", path), null);
});

test("PDF retrieval requires sign-in, refuses non-PDF and discards account-switched responses", async context => {
  let token = null, requested = 0;
  const response = new Response("%PDF-fixture", {headers:{"Content-Type":"application/pdf"}});
  context.mock.method(globalThis, "fetch", async (path, options) => {
    requested++;
    assert.equal(path, "/api/assessment-sessions/s1/cognitive-pdf?attempt=a1");
    assert.equal(options.headers.Authorization, "Bearer owner");
    assert.equal(options.redirect, "error");
    return response.clone();
  });
  context.mock.method(StorageStub, "getItem", () => token);
  const prevWindow = globalThis.window;
  globalThis.window = {location:{origin:"http://localhost"}};
  const prev = globalThis.localStorage;
  globalThis.localStorage = StorageStub;
  try {
    await assert.rejects(getLinkedReportPdf("cognitive", "s1", undefined, "a1"), {status:401});
    assert.equal(requested, 0);
    token = "owner";
    assert.equal((await getLinkedReportPdf("cognitive", "s1", undefined, "a1")).type, "application/pdf");
    globalThis.fetch = async () => new Response("<html></html>", {headers:{"Content-Type":"text/html"}});
    await assert.rejects(getLinkedReportPdf("cognitive", "s1"), /did not return a PDF/);
    globalThis.fetch = async () => { token = "different"; return response.clone(); };
    await assert.rejects(getLinkedReportPdf("cognitive", "s1"), {name:"AbortError"});
  } finally {
    if (prevWindow === undefined) delete globalThis.window;
    else globalThis.window = prevWindow;
    if (prev === undefined) delete globalThis.localStorage;
    else globalThis.localStorage = prev;
  }
});
const StorageStub = { getItem() { return null; } };

test("associated cognitive documents always use immutable report IDs and accept no alternate attempt", () => {
  const path = "/api/reports/report-123/cognitive-pdf";
  assert.equal(reportPdfPath("associated-cognitive", "report-123"), path);
  assert.throws(() => reportPdfPath("associated-cognitive", "report-123", "unrelated-attempt"));
  assert.equal(classify("GET", path)?.kind, "pdf");
  assert.equal(classify("GET", path + "?preview=true")?.kind, "pdf");
  assert.equal(classify("GET", path + "?attempt=unrelated-attempt"), null);
  assert.equal(classify("POST", path), null);
});

test("analysis start forwards at most one tightly scoped expected source", () => {
  const base = "/api/analysis-sessions/ADX-123";
  assert.ok(classify("POST", base));
  assert.ok(classify("POST", base + "?expected_source=src_012abc"));
  for (const query of ["expected_source=", "expected_source=bad/source", "expected_source=x&expected_source=y", "attempt=other"]) {
    assert.equal(classify("POST", base + "?" + query), null);
  }
});

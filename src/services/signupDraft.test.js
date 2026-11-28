import assert from "node:assert/strict";
import test from "node:test";
import { clearSignupDraft, readSignupDraft, writeSignupDraft } from "./signupDraft.js";

test("signup refresh restores deadlines and excludes passwords, codes, and verified tokens", t => {
  const tab = new Map();
  t.mock.method(Date, "now", () => 1000);
  globalThis.window = { sessionStorage: {
    getItem: key => tab.get(key) || null,
    setItem: (key, value) => tab.set(key, value),
    removeItem: key => tab.delete(key),
  } };
  t.after(() => { delete globalThis.window; });
  const draft = {email: "fixture@example.invalid", challenge: "fixture-challenge", resendAt: 61000, expiresAt: 601000};
  writeSignupDraft({...draft, verificationToken: "fixture-token", code: "123456", password: "FixturePass8"});
  assert.deepEqual(readSignupDraft(), draft);
  assert.deepEqual([...tab.values()].map(JSON.parse), [draft]);
  clearSignupDraft();
  assert.equal(readSignupDraft(), null);
  writeSignupDraft({...draft, expiresAt: 999});
  assert.equal(readSignupDraft(), null);
  assert.equal(tab.size, 0);
});

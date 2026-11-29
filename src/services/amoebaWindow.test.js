import assert from "node:assert/strict";
import test from "node:test";
import {
  amoebaDragBox, amoebaWindowBox, nearestAmoebaSize, amoebaSessionKey,
  readAmoebaWindow, saveAmoebaWindow, clearAmoebaWindow, readExplanationSeen, saveExplanationSeen, explanationUnread,
} from "./amoebaWindow.js";

test("positions and sizes stay inside the offset visual viewport", () => {
  const viewport = { x: 40, y: 90, width: 1280, height: 720 };
  const base = amoebaWindowBox(viewport, 1, null);
  assert.deepEqual([base.width, base.height], [400, 500]);
  const moved = amoebaDragBox(viewport, base, -4000, -4000, false);
  assert.deepEqual([moved.x, moved.y], [52, 102]);
  const larger = amoebaDragBox(viewport, moved, -200, 120, true);
  assert.deepEqual([larger.width, larger.height], [600, 620]);
  assert.equal(nearestAmoebaSize(viewport, larger, 1), 2);
  const smaller = amoebaDragBox(viewport, base, 88, -105, true);
  assert.equal(nearestAmoebaSize(viewport, smaller, 1), 0);
});

test("compact view ignores desktop geometry and fits the visible area above a keyboard", () => {
  const viewport = { x: 50, y: 140, width: 360, height: 270 };
  assert.deepEqual(amoebaWindowBox(viewport, 2, { x: 600, y: 650 }), {
    x: 62, y: 152, width: 336, height: 246,
  });
});

test("window preferences are partitioned by stable login ID and clearable", () => {
  const store = new Map();
  globalThis.sessionStorage = {
    getItem: key => store.get(key),
    setItem: (key, value) => store.set(key, value),
    removeItem: key => store.delete(key),
  };
  function token(sid, suffix) {
    const payload = { user_id: "user-a", sid, expires: Date.now() / 1000 + 120 };
    return Buffer.from(JSON.stringify(payload)).toString("base64url") + "." + suffix;
  }
  const key = amoebaSessionKey(token("same", "before"));
  assert.equal(key, amoebaSessionKey(token("same", "after")));
  const state = { size: 2, position: { x: 20, y: 30 }, scrollTop: 91, following: false };
  saveAmoebaWindow(key, state);
  assert.equal(readAmoebaWindow(key).scrollTop, 91);
  assert.equal(readAmoebaWindow(amoebaSessionKey(token("new-login", "cookie"))).position, null);
  clearAmoebaWindow();
  assert.equal(readAmoebaWindow(key).size, 1);
  delete globalThis.sessionStorage;
});


test('explanation notification clears after reading, remains scoped to report and login, and clears on logout',()=>{
  const data=new Map();globalThis.sessionStorage={getItem:k=>data.get(k),setItem:(k,v)=>data.set(k,v),removeItem:k=>data.delete(k)};
  try{const seen=readExplanationSeen('login-a');assert(explanationUnread('report summary','report-a',seen));seen.add('report-a');saveExplanationSeen('login-a',seen);
    assert(!explanationUnread('same report','report-a',readExplanationSeen('login-a')));assert(explanationUnread('new report','report-b',readExplanationSeen('login-a')));assert(explanationUnread('summary','report-a',readExplanationSeen('login-b')));assert(!explanationUnread(null,'report-a',seen));clearAmoebaWindow();assert.equal(readExplanationSeen('login-a').size,0);
  }finally{delete globalThis.sessionStorage;}
});

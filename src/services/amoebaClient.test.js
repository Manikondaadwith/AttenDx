import assert from "node:assert/strict";
import test from "node:test";
import { followAmoebaStream, readAmoebaEvents } from "./amoebaClient.js";

test("AMOEBA stream preserves split Unicode and Markdown across event boundaries", async () => {
  const sent = [
    {type:"snapshot", turns:[]},
    {type:"delta", id:"test", text:"**α", status:"responding"},
    {type:"delta", id:"test", text:"β**", status:"complete"},
  ];
  const bytes = new TextEncoder().encode(sent.map(event=>`data: ${JSON.stringify(event)}\r\n\r\n`).join(""));
  const stream = new ReadableStream({start(controller) {
    for (const value of bytes) controller.enqueue(Uint8Array.of(value));
    controller.close();
  }});
  const received = [];
  await readAmoebaEvents(stream,event=>received.push(event));
  assert.deepEqual(received,sent);
});

const asStream = (...events) => new Response(events.map(event => `data: ${JSON.stringify(event)}\n\n`).join(""));

test("reopens an active stream after EOF and uses the replayed snapshot", async () => {
  const controller = new AbortController();
  const openings = [
    asStream({type:"snapshot", turns:[{id:"test", answer:"part", status:"responding"}]}),
    asStream({type:"snapshot", turns:[{id:"test", answer:"part 2", status:"responding"}]},
      {type:"delta", id:"test", text:"!", status:"complete"}),
  ];
  let count = 0;
  let answer = "";
  await followAmoebaStream(() => openings[count++], event => {
    if (event.type === "snapshot") answer = event.turns[0].answer;
    else answer += event.text;
  }, controller.signal, [0]);
  assert.equal(count, 2);
  assert.equal(answer, "part 2!");
});

test("bounds retries and does not reopen after an abort", async () => {
  const controller = new AbortController();
  let count = 0;
  await assert.rejects(followAmoebaStream(() => {
    count++;
    throw new Error("offline");
  }, () => {}, controller.signal, [0, 0]), /offline/);
  assert.equal(count, 3);
  count = 0;
  await followAmoebaStream(() => {
    count++;
    controller.abort();
    return asStream();
  }, () => assert.fail("an aborted stream must not dispatch events"), controller.signal, [0]);
  assert.equal(count, 1);
});

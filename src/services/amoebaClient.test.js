import assert from "node:assert/strict";
import test from "node:test";
import { readAmoebaEvents } from "./amoebaClient.js";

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

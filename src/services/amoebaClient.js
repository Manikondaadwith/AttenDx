// Direct Vercel function; operation is explicitly allowlisted on both servers.
import { usesVercelGateway } from "./apiUrl.js";

function pilotAmoebaUrl(path) {
  const op = {"":"history","/draft":"draft","/turn":"turn","/stop":"stop","/stream":"stream"}[path];
  if (!op) throw new Error("Invalid Amoeba operation");
  return usesVercelGateway ? `/api/amoeba?op=${op}` : `/api/amoeba${path}`;
}
export const amoebaActive = status => status === "thinking" || status === "responding";

export async function amoebaRequest(path, { signal, method = "GET", body, token = localStorage.getItem("attendx-auth-token"), keepalive } = {}) {
  const headers = {Authorization: `Bearer ${token || ""}`};
  if (body) headers["Content-Type"] = "application/json";
  const response = await fetch(pilotAmoebaUrl(path), {signal, method, headers, keepalive, body:body ? JSON.stringify(body) : undefined});
  if (!response.ok) {
    const details = await response.json().catch(()=>null);
    throw new Error(typeof details?.detail === "string" ? details.detail : "AMOEBA could not connect. Try again.");
  }
  return response;
}

export async function readAmoebaEvents(stream, onEvent) {
  const reader = stream.getReader();
  const decoder = new TextDecoder();
  let buffered = "";
  try {
    for (;;) {
      const {value, done} = await reader.read();
      buffered += done ? decoder.decode() : decoder.decode(value, {stream:true});
      let end;
      while ((end = /\r?\n\r?\n/.exec(buffered))) {
        const event = buffered.slice(0,end.index);
        buffered = buffered.slice(end.index + end[0].length);
        const data = event.split(/\r?\n/).filter(line=>line.startsWith("data:")).map(line=>line.slice(5).trimStart()).join("\n");
        if (data) onEvent(JSON.parse(data));
      }
      if (done) break;
    }
  } finally {
    reader.releaseLock();
  }
}

// Gateway streams can close before the backend finishes. Reopen the read-only
// stream and replay its snapshot; never submit the turn again.
export async function followAmoebaStream(openStream, onEvent, signal, delays = [350, 900, 2000, 3500]) {
  for (let attempt = 0; !signal.aborted; attempt += 1) {
    let active = true;
    try {
      const response = await openStream();
      await readAmoebaEvents(response.body, event => {
        if (signal.aborted) return;
        if (event.type === "snapshot") active = amoebaActive(event.turns.at(-1)?.status);
        else if (event.type === "delta") active = amoebaActive(event.status);
        onEvent(event);
      });
      if (!active || signal.aborted) return;
    } catch (error) {
      if (signal.aborted) return;
      if (attempt >= delays.length) throw error;
    }
    if (attempt >= delays.length) throw new Error("The response stream disconnected.");
    await new Promise(resolve => {
      const done = () => {
        clearTimeout(timer);
        signal.removeEventListener("abort", done);
        resolve();
      };
      const timer = setTimeout(done, delays[attempt]);
      signal.addEventListener("abort", done, { once: true });
      if (signal.aborted) done();
    });
  }
}

export const ariaActive = status => status === "thinking" || status === "responding";

export async function ariaRequest(path, { signal, method = "GET", body, token = localStorage.getItem("attendx-auth-token"), keepalive } = {}) {
  const headers = {Authorization: `Bearer ${token || ""}`};
  if (body) headers["Content-Type"] = "application/json";
  const response = await fetch(`/api/aria${path}`, {signal, method, headers, keepalive, body:body ? JSON.stringify(body) : undefined});
  if (!response.ok) {
    const details = await response.json().catch(()=>null);
    throw new Error(typeof details?.detail === "string" ? details.detail : "ARIA could not connect. Try again.");
  }
  return response;
}

export async function readAriaEvents(stream, onEvent) {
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

import { useCallback, useEffect, useRef, useState } from "react";
import { amoebaRequest } from "../services/amoebaClient.js";

export function useAmoebaDraft(credential) {
  const [text, setText] = useState("");
  const draft = useRef({ text: "", version: 0 });
  const savedVersion = useRef(0);
  const timer = useRef(null);

  const save = useCallback(() => {
    const pending = draft.current;
    if (pending.version <= savedVersion.current) return;
    amoebaRequest("/draft", { token: credential.current, method: "PUT", body: pending, keepalive: true })
      .then(() => { savedVersion.current = Math.max(savedVersion.current, pending.version); })
      .catch(() => { /* Retry on the next edit or before the document is hidden. */ });
  }, [credential]);

  useEffect(() => {
    window.addEventListener("pagehide", save);
    const onVisibility = () => { if (document.hidden) save(); };
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      clearTimeout(timer.current);
      window.removeEventListener("pagehide", save);
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [save]);

  const restore = useCallback((text, version) => {
    if (draft.current.version > version) return;
    savedVersion.current = version;
    draft.current = { text, version };
    setText(text);
  }, []);

  const update = useCallback((text, flush = false) => {
    if (text === draft.current.text) return;
    const now = Math.floor((performance.timeOrigin + performance.now()) * 1000);
    draft.current = { text, version: Math.max(now, draft.current.version + 1) };
    setText(text);
    clearTimeout(timer.current);
    if (flush) save();
    else timer.current = setTimeout(save, 200);
  }, [save]);

  return { text, draft, update, restore };
}

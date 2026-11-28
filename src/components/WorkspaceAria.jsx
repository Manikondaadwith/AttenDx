import { lazy, Suspense, useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { ArrowUp, Check, Copy, Minus, Square } from "lucide-react";
import AriaMark from "./AriaMark.jsx";
import { useAriaDraft } from "./useAriaDraft.js";
import { useAriaWindow } from "./useAriaWindow.js";
import { ariaActive, ariaRequest, readAriaEvents } from "../services/ariaClient.js";
import "./workspace-aria.css";

const AriaMessage = lazy(() => import("./AriaMessage.jsx"));
const panelStyle = ({ x: left, y: top, width, height }) => ({ left, top, width, height });

function CopyAnswer({ answer }) {
  const [copied, setCopied] = useState(false);
  async function copy() {
    try { await navigator.clipboard.writeText(answer); setCopied(true); }
    catch { setCopied(false); }
  }
  const label = copied ? "Response copied" : "Copy response";
  return <button className="aria-copy" type="button" onClick={copy} aria-label={label} title={label}>
    {copied ? <Check size={14}/> : <Copy size={14}/>}
  </button>;
}

export default function WorkspaceAria({ hidden, route, analysisId, sessionKey, token }) {
  const [open, setOpen] = useState(false);
  const [turns, setTurns] = useState([]);
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");
  const [disconnected, setDisconnected] = useState(false);
  const [flash, setFlash] = useState(null);
  const [hover, setHover] = useState(false);
  const credential = useRef(token);
  credential.current = token;
  const { text: draft, draft: draftRef, update: setDraft, restore: restoreDraft } = useAriaDraft(credential);
  const visible = open && !hidden;
  const floating = useAriaWindow(sessionKey, visible);
  const launcher = useRef(null);
  const composer = useRef(null);
  const transcript = useRef(null);
  const messages = useRef(null);
  const restoreScroll = useRef(true);
  const stream = useRef(null);
  const request = useRef(null);
  const history = useRef(null);
  const loaded = useRef(false);
  const latest = turns.at(-1);
  const generating = submitting || ariaActive(latest?.status);

  const connect = useCallback(async () => {
    stream.current?.abort();
    const controller = new AbortController();
    stream.current = controller;
    setDisconnected(false);
    let active = true;
    try {
      const response = await ariaRequest("/stream", { signal: controller.signal, token: credential.current });
      await readAriaEvents(response.body, event => {
        if (controller.signal.aborted) return;
        if (event.type === "snapshot") {
          active = ariaActive(event.turns.at(-1)?.status);
          setTurns(event.turns);
        } else if (event.type === "delta") {
          active = ariaActive(event.status);
          setTurns(previous => previous.map(turn => turn.id === event.id
            ? { ...turn, answer: turn.answer + event.text, status: event.status, notice: event.notice } : turn));
        }
      });
      if (active && !controller.signal.aborted) setDisconnected(true);
    } catch {
      if (!controller.signal.aborted) setDisconnected(true);
    }
  }, []);

  const loadConversation = useCallback(async () => {
    if (history.current) return;
    const controller = new AbortController();
    history.current = controller;
    setLoading(true);
    setError("");
    try {
      const response = await ariaRequest("", { signal: controller.signal, token: credential.current });
      const result = await response.json();
      if (controller.signal.aborted) return;
      restoreDraft(result.draft ?? "", result.draftVersion ?? 0);
      loaded.current = true;
      setTurns(result.turns);
      if (ariaActive(result.turns.at(-1)?.status)) connect();
    } catch (reason) {
      if (!controller.signal.aborted) setError(reason.message);
    } finally {
      if (!controller.signal.aborted) setLoading(false);
      if (history.current === controller) history.current = null;
    }
  }, [connect, restoreDraft]);

  useEffect(() => {
    loadConversation();
    return () => {
      history.current?.abort();
      history.current = null;
      request.current?.abort();
      stream.current?.abort();
    };
  }, [loadConversation]);

  function positionScroll() {
    const element = transcript.current;
    if (restoreScroll.current) {
      if (!loaded.current) return;
      element.scrollTop = floating.scroll.current.following ? element.scrollHeight : floating.scroll.current.scrollTop;
      restoreScroll.current = false;
    } else if (floating.scroll.current.following) {
      element.scrollTop = element.scrollHeight;
    }
  }

  useLayoutEffect(() => {
    if (!visible) { restoreScroll.current = true; return; }
    positionScroll();
  }, [visible, loading, turns, floating.box.height, floating.box.width]);

  useLayoutEffect(() => {
    if (!visible) return;
    const observer = new ResizeObserver(positionScroll);
    observer.observe(messages.current);
    observer.observe(transcript.current);
    return () => observer.disconnect();
  }, [visible]);

  useLayoutEffect(() => {
    if (!visible) return;
    const field = composer.current;
    field.style.height = "auto";
    field.style.height = `${field.scrollHeight}px`;
  }, [draft, visible, floating.box.width]);

  const failed = error || disconnected || (["error", "interrupted", "rate_limited"].includes(latest?.status) && latest.notice);
  useEffect(() => {
    if (failed) setFlash({ state: "error" });
  }, [failed]);
  useEffect(() => {
    if (!flash) return;
    const timer = setTimeout(() => setFlash(null), flash.state === "opening" ? 440 : 620);
    return () => clearTimeout(timer);
  }, [flash]);

  function close() {
    setOpen(false);
    setHover(false);
    launcher.current?.focus({ preventScroll: true });
  }
  function toggle() {
    if (open) { close(); return; }
    if (!generating && flash?.state !== "error") setFlash({ state: "opening" });
    setOpen(true);
  }

  async function send(resumeTurn) {
    if (!loaded.current || request.current || generating || (!resumeTurn && !draft.trim())) return;
    const controller = new AbortController();
    const submittedDraft = draftRef.current;
    request.current = controller;
    setSubmitting(true);
    setError("");
    try {
      const response = await ariaRequest("/turn", {
        method: "POST", signal: controller.signal, token: credential.current,
        body: { message: resumeTurn ? "" : draft.trim(), route, analysis_id: analysisId || null, resume_turn: resumeTurn || null },
      });
      const { turns } = await response.json();
      if (controller.signal.aborted) return;
      if (!resumeTurn && submittedDraft === draftRef.current) setDraft("", true);
      floating.saveScroll(transcript.current?.scrollTop || 0, true);
      setTurns(turns);
      connect();
    } catch (reason) {
      if (!controller.signal.aborted) setError(reason.message);
    } finally {
      if (!controller.signal.aborted) setSubmitting(false);
      if (request.current === controller) request.current = null;
    }
  }

  async function stop() {
    try {
      await ariaRequest("/stop", { method: "POST", token: credential.current });
      if (disconnected) connect();
    } catch (reason) { setError(reason.message); }
  }

  const logoState = generating && !disconnected
    ? latest?.status === "responding" ? "responding" : "thinking"
    : flash?.state || (latest?.status === "complete" || latest?.status === "stopped" ? "complete" : "idle");
  const launcherState = hover && (logoState === "idle" || logoState === "complete") ? "hover" : logoState;
  // Keep the panel mounted while minimized so live responses and the transcript's DOM stay intact.
  return createPortal(<div className="ad-aria-floating" hidden={hidden}
    onKeyDown={event => { if (event.key === "Escape" && visible) { event.stopPropagation(); close(); } }}>
    <button ref={launcher} type="button" className="ad-aria-launch" style={panelStyle(floating.launcherBox)}
      aria-label="Ask ARIA" aria-expanded={visible} aria-controls="workspace-aria-panel" onClick={toggle}
      onPointerEnter={event => { if (event.pointerType !== "touch") setHover(true); }} onPointerLeave={() => setHover(false)}
      onFocus={event => { if (event.target.matches(":focus-visible")) setHover(true); }} onBlur={() => setHover(false)}>
      <AriaMark size={floating.compact ? 56 : 68} state={hidden ? "idle" : launcherState}/>
      <span aria-hidden="true" className="ad-aria-tooltip">Ask ARIA</span>
    </button>
    <section className="aria-chat" hidden={!visible} inert={visible ? undefined : ""}
      data-compact={floating.compact} data-interacting={floating.interacting}
      style={{ ...panelStyle(floating.box), "--aria-panel-height": `${floating.box.height}px` }}
      id="workspace-aria-panel" aria-label="ARIA conversation">
      <header className="aria-chat-header">
        <div className="aria-drag-region" tabIndex={floating.compact ? undefined : 0}
          aria-label={floating.compact ? undefined : "Move ARIA window with the arrow keys"}
          aria-keyshortcuts={floating.compact ? undefined : "ArrowLeft ArrowRight ArrowUp ArrowDown"}
          {...floating.drag}>
          <AriaMark size={42} state={visible ? logoState : "idle"}/>
          <div className="aria-chat-title"><strong>ARIA</strong><small>Assessment and Research Insight Assistant</small></div>
        </div>
        <button className="aria-minimize" type="button" onClick={close} aria-label="Minimize ARIA" title="Minimize">
          <Minus size={18}/>
        </button>
      </header>
      <div className="aria-transcript" ref={transcript} tabIndex={0} aria-label="Conversation transcript" onScroll={event => {
        if (!visible || restoreScroll.current) return;
        const element = event.currentTarget;
        floating.saveScroll(element.scrollTop, element.scrollHeight - element.scrollTop - element.clientHeight < 56);
      }}>
        <div className="aria-messages" ref={messages}>
          {!floating.privacySeen && <aside className="aria-first-use" aria-label="ARIA privacy notice">
            <p>ARIA sends messages to Groq for AI processing. Leave out private or participant information.</p>
            <button type="button" onClick={() => { floating.dismissPrivacy(); composer.current?.focus(); }}>Got it</button>
          </aside>}
          {loading && <p className="aria-loading" role="status">Opening conversation…</p>}
          {!loading && !turns.length && !error && <div className="aria-greeting"><AriaMark size={110}/><p>How can I help?</p></div>}
          {turns.map(turn => <article className="aria-turn" key={turn.id}>
            <p className="aria-question">{turn.question}</p>
            {turn.answer && <Suspense fallback={<p className="aria-plain-answer">{turn.answer}</p>}><AriaMessage>{turn.answer}</AriaMessage></Suspense>}
            {turn.status === "thinking" && !turn.answer && <p className="aria-loading" role="status">Waiting for ARIA…</p>}
            {!ariaActive(turn.status) && <div className="aria-turn-actions">
              {turn.answer && <CopyAnswer answer={turn.answer}/>}
              {turn.notice && <small role="status">{turn.notice}</small>}
              {turn.notice && turn.id === latest?.id && <button type="button" onClick={() => send(turn.id)} disabled={submitting}>{turn.answer ? "Continue response" : "Retry response"}</button>}
            </div>}
          </article>)}
          {disconnected && <p className="aria-notice" role="alert">The response stream disconnected. <button type="button" onClick={connect}>Reconnect</button></p>}
          {error && <p className="aria-notice" role="alert">{error} {!loaded.current && <button type="button" onClick={loadConversation}>Retry connection</button>}</p>}
        </div>
      </div>
      <form className="aria-compose" onSubmit={event => { event.preventDefault(); if (generating) stop(); else send(); }}>
        <div className="aria-composer">
          <textarea ref={composer} value={draft} onChange={event => setDraft(event.target.value)} aria-label="Ask ARIA" placeholder="Ask ARIA..."
            rows={1} maxLength={6000} aria-describedby="aria-help-footer" onKeyDown={event => {
              if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) { event.preventDefault(); send(); }
            }}/>
          <button type="submit" disabled={loading || submitting || (!generating && (!loaded.current || !draft.trim()))}
            aria-label={generating ? "Stop generating" : "Send message"}>
            {generating ? <Square size={15} fill="currentColor"/> : <ArrowUp size={19}/>}
          </button>
        </div>
        <p id="aria-help-footer" className="aria-footer">Research assistance, not clinical diagnosis.</p>
      </form>
      {!floating.compact && <button className="aria-resize" type="button" aria-label="Resize ARIA window with the arrow keys"
        aria-keyshortcuts="ArrowLeft ArrowRight ArrowUp ArrowDown" title="Resize ARIA window" {...floating.resize}>
        <svg width="15" height="15" viewBox="0 0 15 15" aria-hidden="true" fill="none" stroke="currentColor" strokeLinecap="round">
          <path d="m3 12 9-9M3 8l5-5m-1 9 5-5"/>
        </svg>
      </button>}
    </section>
  </div>, document.body);
}

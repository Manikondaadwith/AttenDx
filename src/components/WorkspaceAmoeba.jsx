import { lazy, Suspense, useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { ArrowUp, Check, Copy, Minus, Square } from "lucide-react";
import AmoebaMark from "./AmoebaMark.jsx";
import { useAmoebaDraft } from "./useAmoebaDraft.js";
import { useAmoebaWindow } from "./useAmoebaWindow.js";
import { amoebaActive, amoebaRequest, readAmoebaEvents } from "../services/amoebaClient.js";
import "./workspace-amoeba.css";

const AmoebaMessage = lazy(() => import("./AmoebaMessage.jsx"));
const panelStyle = ({ x: left, y: top, width, height }) => ({ left, top, width, height });

function CopyAnswer({ answer }) {
  const [copied, setCopied] = useState(false);
  async function copy() {
    try { await navigator.clipboard.writeText(answer); setCopied(true); }
    catch { setCopied(false); }
  }
  const label = copied ? "Response copied" : "Copy response";
  return <button className="amoeba-copy" type="button" onClick={copy} aria-label={label} title={label}>
    {copied ? <Check size={14}/> : <Copy size={14}/>}
  </button>;
}

export default function WorkspaceAmoeba({ hidden, route, analysisId, sessionKey, token }) {
  const [open, setOpen] = useState(false);
  const [sharing, setSharing] = useState(null);
  const scopedSharing = sharing?.reportId === analysisId && route === "Analysis" ? sharing.mode : null;
  const suggested = route === "Analysis" ? ["Explain this report", "Compare with my previous report"]
    : route === "Analysis progress" || route === "Multimodal analysis" ? ["What is happening right now?", "What should I do next?"]
    : route === "Cognitive assessment" ? ["How do these tasks work?"] : ["Where can I find my reports?"];
  const [turns, setTurns] = useState([]);
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");
  const [disconnected, setDisconnected] = useState(false);
  const [flash, setFlash] = useState(null);
  const [hover, setHover] = useState(false);
  const credential = useRef(token);
  credential.current = token;
  const { text: draft, draft: draftRef, update: setDraft, restore: restoreDraft } = useAmoebaDraft(credential);
  const visible = open && !hidden;
  const floating = useAmoebaWindow(sessionKey, visible);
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
  const generating = submitting || amoebaActive(latest?.status);

  const connect = useCallback(async () => {
    stream.current?.abort();
    const controller = new AbortController();
    stream.current = controller;
    setDisconnected(false);
    let active = true;
    try {
      const response = await amoebaRequest("/stream", { signal: controller.signal, token: credential.current });
      await readAmoebaEvents(response.body, event => {
        if (controller.signal.aborted) return;
        if (event.type === "snapshot") {
          active = amoebaActive(event.turns.at(-1)?.status);
          setTurns(event.turns);
        } else if (event.type === "delta") {
          active = amoebaActive(event.status);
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
      const response = await amoebaRequest("", { signal: controller.signal, token: credential.current });
      const result = await response.json();
      if (controller.signal.aborted) return;
      restoreDraft(result.draft ?? "", result.draftVersion ?? 0);
      loaded.current = true;
      setTurns(result.turns);
      if (amoebaActive(result.turns.at(-1)?.status)) connect();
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

  useEffect(() => {
    setSharing(null);
    if (route !== "Analysis" || !analysisId) return;
    const explain = () => {
      setOpen(true);
      setDraft("Explain my current report in plain language.");
      setTimeout(() => composer.current?.focus(), 0);
    };
    window.addEventListener("attendx-explain-report", explain);
    return () => window.removeEventListener("attendx-explain-report", explain);
  }, [route, analysisId, setDraft]);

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
      const response = await amoebaRequest("/turn", {
        method: "POST", signal: controller.signal, token: credential.current,
        body: { message: resumeTurn ? "" : draft.trim(), route, analysis_id: analysisId || null, resume_turn: resumeTurn || null, report_access: resumeTurn ? null : scopedSharing },
      });
      const { turns } = await response.json();
      if (controller.signal.aborted) return;
      if (!resumeTurn) {
        if (submittedDraft === draftRef.current) setDraft("", true);
        setSharing(null);
      }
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
      await amoebaRequest("/stop", { method: "POST", token: credential.current });
      if (disconnected) connect();
    } catch (reason) { setError(reason.message); }
  }

  const logoState = generating && !disconnected
    ? latest?.status === "responding" ? "responding" : "thinking"
    : flash?.state || (latest?.status === "complete" || latest?.status === "stopped" ? "complete" : "idle");
  const launcherState = hover && (logoState === "idle" || logoState === "complete") ? "hover" : logoState;
  // Keep the panel mounted while minimized so live responses and the transcript's DOM stay intact.
  return createPortal(<div className="ad-amoeba-floating" hidden={hidden}
    onKeyDown={event => { if (event.key === "Escape" && visible) { event.stopPropagation(); close(); } }}>
    <button ref={launcher} type="button" className="ad-amoeba-launch" style={panelStyle(floating.launcherBox)}
      aria-label="Ask Amoeba" aria-expanded={visible} aria-controls="workspace-amoeba-panel" onClick={toggle}
      onPointerEnter={event => { if (event.pointerType !== "touch") setHover(true); }} onPointerLeave={() => setHover(false)}
      onFocus={event => { if (event.target.matches(":focus-visible")) setHover(true); }} onBlur={() => setHover(false)}>
      <AmoebaMark size={floating.compact ? 56 : 68} state={hidden ? "idle" : launcherState}/>
      <span aria-hidden="true" className="ad-amoeba-tooltip">Ask Amoeba</span>
    </button>
    <section className="amoeba-chat" hidden={!visible} inert={visible ? undefined : ""}
      data-compact={floating.compact} data-interacting={floating.interacting}
      style={{ ...panelStyle(floating.box), "--amoeba-panel-height": `${floating.box.height}px` }}
      id="workspace-amoeba-panel" aria-label="Amoeba conversation">
      <header className="amoeba-chat-header">
        <div className="amoeba-drag-region" tabIndex={floating.compact ? undefined : 0}
          aria-label={floating.compact ? undefined : "Move Amoeba window with the arrow keys"}
          aria-keyshortcuts={floating.compact ? undefined : "ArrowLeft ArrowRight ArrowUp ArrowDown"}
          {...floating.drag}>
          <AmoebaMark size={42} state={visible ? logoState : "idle"}/>
          <div className="amoeba-chat-title"><strong>Amoeba</strong><small>Adaptive Multimodal Overview and Evidence-Based Assistance</small></div>
        </div>
        <button className="amoeba-minimize" type="button" onClick={close} aria-label="Minimize Amoeba" title="Minimize">
          <Minus size={18}/>
        </button>
      </header>
      <div className="amoeba-transcript" ref={transcript} tabIndex={0} aria-label="Conversation transcript" onScroll={event => {
        if (!visible || restoreScroll.current) return;
        const element = event.currentTarget;
        floating.saveScroll(element.scrollTop, element.scrollHeight - element.scrollTop - element.clientHeight < 56);
      }}>
        <div className="amoeba-messages" ref={messages}>
          {!floating.privacySeen && <aside className="amoeba-first-use" aria-label="Amoeba privacy notice">
            <p>Amoeba sends messages to Groq for AI processing. Leave out private or participant information.</p>
            <button type="button" onClick={() => { floating.dismissPrivacy(); composer.current?.focus(); }}>Got it</button>
          </aside>}
          {loading && <p className="amoeba-loading" role="status">Opening conversation…</p>}
          {!loading && !turns.length && !error && <div className="amoeba-greeting"><AmoebaMark size={110}/><p>How can I help?</p></div>}
          {turns.map(turn => <article className="amoeba-turn" key={turn.id}>
            <p className="amoeba-question">{turn.question}</p>
            {turn.answer && <Suspense fallback={<p className="amoeba-plain-answer">{turn.answer}</p>}><AmoebaMessage>{turn.answer}</AmoebaMessage></Suspense>}
            {turn.status === "thinking" && !turn.answer && <p className="amoeba-loading" role="status">Waiting for Amoeba…</p>}
            {!amoebaActive(turn.status) && <div className="amoeba-turn-actions">
              {turn.answer && <CopyAnswer answer={turn.answer}/>}
              {turn.notice && <small role="status">{turn.notice}</small>}
              {turn.notice && turn.id === latest?.id && <button type="button" onClick={() => send(turn.id)} disabled={submitting}>{turn.answer ? "Continue response" : "Retry response"}</button>}
            </div>}
          </article>)}
          {disconnected && <p className="amoeba-notice" role="alert">The response stream disconnected. <button type="button" onClick={connect}>Reconnect</button></p>}
          {error && <p className="amoeba-notice" role="alert">{error} {!loaded.current && <button type="button" onClick={loadConversation}>Retry connection</button>}</p>}
        </div>
      </div>
      <form className="amoeba-compose" onSubmit={event => { event.preventDefault(); if (generating) stop(); else send(); }}>
        {!generating && !draft.trim() && <div className="amoeba-suggestions" aria-label="Suggested questions">
          {suggested.map(question => <button key={question} type="button" onClick={() => {
            setDraft(question); composer.current?.focus();
          }}>{question}</button>)}
        </div>}
        {route === "Analysis" && analysisId && <label className="amoeba-report-access">
          Share a report summary with Groq for this reply
          <select disabled={generating} value={scopedSharing || ""} onChange={event => {
            setSharing(event.target.value ? {reportId: analysisId, mode: event.target.value} : null);
          }}>
            <option value="">No sharing</option>
            <option value="current">Current self-assessment</option>
            <option value="compare">Current and previous eligible self-assessments</option>
          </select>
        </label>}
        <div className="amoeba-composer">
          <textarea ref={composer} value={draft} onChange={event => setDraft(event.target.value)} aria-label="Ask Amoeba" placeholder="Ask Amoeba..."
            rows={1} maxLength={6000} aria-describedby="amoeba-help-footer" onKeyDown={event => {
              if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) { event.preventDefault(); send(); }
            }}/>
          <button type="submit" disabled={loading || submitting || (!generating && (!loaded.current || !draft.trim()))}
            aria-label={generating ? "Stop generating" : "Send message"}>
            {generating ? <Square size={15} fill="currentColor"/> : <ArrowUp size={19}/>}
          </button>
        </div>
        <p id="amoeba-help-footer" className="amoeba-footer">Research assistance, not clinical diagnosis.</p>
      </form>
      {!floating.compact && <button className="amoeba-resize" type="button" aria-label="Resize Amoeba window with the arrow keys"
        aria-keyshortcuts="ArrowLeft ArrowRight ArrowUp ArrowDown" title="Resize Amoeba window" {...floating.resize}>
        <svg width="15" height="15" viewBox="0 0 15 15" aria-hidden="true" fill="none" stroke="currentColor" strokeLinecap="round">
          <path d="m3 12 9-9M3 8l5-5m-1 9 5-5"/>
        </svg>
      </button>}
    </section>
  </div>, document.body);
}

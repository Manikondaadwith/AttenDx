import { useRef, useState } from "react";
import { ArrowRight, ChevronDown, LoaderCircle } from "lucide-react";
import AmoebaMark from "./AmoebaMark.jsx";
import "../pages/public-research-tokens.css";
import "./workspace-setup.css";

function readDraft(key) {
  try { return JSON.parse(sessionStorage.getItem(key)) || {}; }
  catch { return {}; }
}

export default function WorkspaceSetup({ accountId, onComplete, onSignOut }) {
  const draftKey = `attendx-workspace-setup:${accountId}`;
  const [draft, setDraft] = useState(() => readDraft(draftKey));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const pending = useRef(false);
  const name = draft.name || "";
  const tour = draft.tour ?? true;
  const trimmed = name.trim();
  const [initial, ...rest] = trimmed.split(/\s+/u)[0];
  const firstName = initial ? initial.toLocaleUpperCase() + rest.join("") : "";
  const length = Array.from(trimmed).length;
  const invalid = length > 80;

  function updateDraft(patch) {
    const next = {...draft, ...patch};
    setDraft(next);
    setError("");
    try { sessionStorage.setItem(draftKey, JSON.stringify(next)); } catch { /* Drafts are optional. */ }
  }

  async function finish(event) {
    event.preventDefault();
    if (pending.current || !trimmed || invalid) return;
    pending.current = true;
    setBusy(true);
    setError("");
    try {
      const response = await fetch("/api/onboarding", {
        method: "POST",
        headers: { "Content-Type": "application/json", Authorization: "Bearer " + localStorage.getItem("attendx-auth-token") },
        body: JSON.stringify({ name: trimmed, tour_requested: tour }),
      });
      const state = await response.json();
      if (!response.ok) throw new Error(typeof state.detail === "string" ? state.detail : "Could not save your setup. Try again.");
      try { sessionStorage.removeItem(draftKey); } catch { /* The completed profile is server-side. */ }
      await onComplete(state);
    } catch (reason) {
      setError(reason instanceof TypeError ? "Could not connect to AttenDx. Try again." : reason.message);
    } finally {
      pending.current = false;
      setBusy(false);
    }
  }

  return <div className="attendx-onboarding">
    <header className="ad-public-header">
      <span className="ad-public-brand"><img src="/assets/attendx-logo-symbol.png" alt=""/>AttenDx</span>
      <button type="button" className="ad-public-link" onClick={onSignOut} disabled={busy}>Sign out</button>
    </header>
    <main className="ad-onboarding-main" aria-labelledby="workspace-welcome">
      <div className="ad-onboarding-intro">
        <p className="ad-onboarding-kicker">Getting started</p>
        <h1 id="workspace-welcome">{firstName ? <>Welcome, <bdi>{firstName}</bdi>.</> : "Welcome to AttenDx."}</h1>
        <p>Set up your workspace and start exploring your research.</p>
      </div>
      <form className="ad-onboarding-form" onSubmit={finish} aria-busy={busy}>
        <div className="ad-onboarding-name">
          <label htmlFor="workspace-display-name">What should we call you?</label>
          <input id="workspace-display-name" autoComplete="name" spellCheck={false} placeholder="Enter your display name" required
            aria-describedby={invalid ? "workspace-name-error" : "workspace-name-help"} aria-invalid={invalid || undefined}
            value={name} disabled={busy} onChange={event => updateDraft({name: event.target.value})}/>
          {invalid ? <p id="workspace-name-error" role="alert">Use 80 characters or fewer.</p>
            : <p id="workspace-name-help">You can change this anytime in settings.</p>}
        </div>
        <label className="ad-onboarding-tour">
          <input type="checkbox" role="switch" aria-label="Show me around" aria-describedby="workspace-tour-help"
            checked={tour} disabled={busy} onChange={event => updateDraft({tour: event.target.checked})}/>
          <span><strong>Show me around</strong><small id="workspace-tour-help">
            {tour ? "Take a quick guided tour — no uploads or tasks required." : "Go directly to your workspace."}
          </small></span>
        </label>
        {error && <p role="alert" className="ad-onboarding-error">{error}</p>}
        <button className="ad-onboarding-enter" disabled={busy || !trimmed || invalid}
          aria-label={busy ? "Opening workspace" : undefined}>
          Enter workspace
          <span className="ad-onboarding-enter-icon" aria-hidden="true">
            {busy ? <LoaderCircle className="ad-onboarding-spinner" size={16}/> : <ArrowRight size={16}/>}
          </span>
        </button>
      </form>
      <details className="ad-onboarding-amoeba">
        <summary>
          <span className="ad-onboarding-amoeba-mark"><AmoebaMark size={100}/></span>
          <span>
            <strong>Meet Amoeba.</strong>
            <small>Your intelligent research companion.</small>
            <span className="ad-onboarding-discover">Discover Amoeba <ChevronDown size={14} aria-hidden="true"/></span>
          </span>
        </summary>
        <div className="ad-onboarding-amoeba-copy">
          <h2>Adaptive Multimodal Overview and Evidence-Based Assistance</h2>
          <p>Amoeba will help you navigate AttenDx, understand assessment concepts and explore the research behind your results. It can explain saved reports within AttenDx. Sharing report summaries with the external AI provider is optional.</p>
          <p className="ad-onboarding-amoeba-note">Available when you need it. Always optional.</p>
        </div>
      </details>
    </main>
  </div>;
}

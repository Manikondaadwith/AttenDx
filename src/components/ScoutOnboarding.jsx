import { useEffect, useRef, useState } from "react";
import { ArrowRight, MessageCircle, Send } from "lucide-react";
import "./guided-access.css";

const profiles = { personal: "For myself", professional: "For other participants" };

export default function ScoutOnboarding({ onComplete, onSignOut }) {
  const [tourIndex, setTourIndex] = useState(0);
  const tour = [
    {title:"Your dashboard", text:"This is your starting point. Add EEG first, then MRI in the same session. Each upload card shows what to do next."},
    {title:"Behavioral assessment", text:"Ready for the tasks? Focus and Rule Shift open in a distraction-free view. You can also do these on their own from Behavioral Assessment and see just your task results."},
    {title:"Reports and history", text:"Once all three inputs are saved, run analysis. Analysis History keeps your reports and downloadable PDFs together. You can leave while the report is prepared; the app emails it when ready."},
    {title:"Your workspace, your pace", text:"Participants keeps different people’s sessions separate. Your account menu has name editing and account deletion. Tap Scout whenever you need help, and minimize me when you want more space. You’re ready!"},
  ];
  const [step, setStep] = useState("name");
  const [messages, setMessages] = useState([]);
  const [draft, setDraft] = useState("");
  const [name, setName] = useState("");
  const [role, setRole] = useState("");
  const [typing, setTyping] = useState(true);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const history = useRef(null);

  useEffect(() => {
    setTyping(true);
    const prompt = {
      name: "Hey, I’m Scout — your Session Companion for Onboarding and Understanding Tasks. I’ll help you find your way. What should I call you?",
      role: `Nice to meet you, ${name}. Will you assess yourself or other people? “For myself” reuses your own setup. “For other participants” keeps separate records and consent for each person. Both give you the same tools.`,
      tour: tour[tourIndex].text,
    }[step];
    const timer = window.setTimeout(() => {
      setMessages(current => [...current, { role: "assistant", text: prompt }]);
      setTyping(false);
    }, 460);
    return () => window.clearTimeout(timer);
  }, [step, name, tourIndex]);

  useEffect(() => {
    const panel = history.current;
    if (panel) panel.scrollTop = panel.scrollHeight;
  }, [messages, typing]);

  function sendName(event) {
    event.preventDefault();
    const value = draft.trim();
    if (!value || typing) return;
    setName(value);
    setDraft("");
    setMessages(current => [...current, { role: "user", text: value }]);
    setStep("role");
  }
  function chooseRole(value) {
    if (typing) return;
    setRole(value);
    setMessages(current => [...current, { role: "user", text: profiles[value] }]);
    setStep("tour");
  }
  async function finish() {
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      const response = await fetch("/api/onboarding", {
        method: "POST", headers: { "Content-Type": "application/json", Authorization: "Bearer " + localStorage.getItem("attendx-auth-token") },
        body: JSON.stringify({ name, role }),
      });
      const state = await response.json();
      if (!response.ok) throw new Error(typeof state.detail === "string" ? state.detail : "Could not save your setup. Please retry.");
      await onComplete(state);
    } catch (reason) { setError(reason.message); }
    finally { setBusy(false); }
  }
  return <main className="guided-access">
    <header className="guided-access-brand"><span><img src="/assets/attendx-logo-symbol.png" alt=""/> AttenDx</span><button onClick={onSignOut} disabled={busy}>Sign out</button></header>
    <section className="scout-setup-chat" aria-labelledby="setup-heading">
      <header><span className="setup-chat-icon"><MessageCircle size={21}/></span><div><h1 id="setup-heading">Scout</h1><p>Workspace setup</p></div></header>
      <div className="setup-transcript scout-messages" role="log" aria-label="Scout conversation" ref={history}>
        {messages.map(({role, text}, index) => <p key={index} className={`scout-message ${role}`}>{text}</p>)}
        {typing && <div className="scout-typing" role="status" aria-label="Scout is typing"><span/><span/><span/></div>}
      </div>
      <div className="setup-chat-actions">
        {step === "name" && <form className="scout-composer" onSubmit={sendName}>
          <input aria-label="Your name" autoComplete="given-name" placeholder="Type your name…" value={draft} maxLength={80} onChange={event => setDraft(event.target.value)} disabled={typing}/>
          <button aria-label="Send" disabled={typing || !draft.trim()}><Send size={18}/></button>
        </form>}
        {step === "role" && !typing && <div className="setup-choices">{Object.entries(profiles).map(([value, label]) => <button key={value} type="button" className="secondary-button" onClick={() => chooseRole(value)}>{label}</button>)}</div>}
        {step === "tour" && <div className="setup-tour-progress"><span>{tourIndex + 1} of {tour.length}</span><strong>{tour[tourIndex].title}</strong></div>}
        {step === "tour" && !typing && tourIndex < tour.length - 1 && <button className="primary-button" onClick={() => {setMessages(current => [...current, {role:"user", text:tourIndex === 0 ? "Show me the tasks" : tourIndex === 1 ? "How do reports work?" : "What else should I know?"}]);setTyping(true);setTourIndex(index => index + 1);}}> {tourIndex === 0 ? "Show me the tasks" : tourIndex === 1 ? "How do reports work?" : "What else?"} <ArrowRight size={16}/></button>}
        {step === "tour" && !typing && tourIndex === tour.length - 1 && <button className="primary-button" disabled={busy} onClick={finish}>{busy ? "Opening…" : "Open dashboard"} <ArrowRight size={16}/></button>}
        {error && <p role="alert" className="login-error">{error}</p>}
      </div>
    </section>
  </main>;
}

import { pilotAssessmentUrl } from "../services/pilotAssessmentUrl.js";
import { useState } from "react";
import { Trash2 } from "lucide-react";

export default function AccountSettings({ onClose, onDeleted, user, onUpdated, autoReportEmail=true, onAutoReportEmail, emailPreferenceBusy=false, emailPreferenceError="" }) {
  const [name, setName] = useState(user?.name || "");
  const [saved, setSaved] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function saveName(event) {
    event.preventDefault();
    if (busy || !name.trim()) return;
    setBusy(true); setError(""); setSaved(false);
    try {
      const response = await fetch(pilotAssessmentUrl("/api/onboarding/profile"), {
        method: "PATCH",
        headers: { "Content-Type": "application/json", Authorization: "Bearer " + localStorage.getItem("attendx-auth-token") },
        body: JSON.stringify({ name: name.trim() }),
      });
      const body = await response.json();
      if (!response.ok) throw new Error(typeof body.detail === "string" ? body.detail : "Could not save your name.");
      onUpdated?.(body); setName(name.trim()); setSaved(true);
    } catch (reason) { setError(reason.message); }
    finally { setBusy(false); }
  }

  async function submit(event) {
    event.preventDefault();
    if (busy || !password) return;
    setBusy(true);
    setError("");
    try {
      const response = await fetch(pilotAssessmentUrl("/api/account/delete"), {
        method: "POST",
        headers: { "Content-Type": "application/json", Authorization: "Bearer " + localStorage.getItem("attendx-auth-token") },
        body: JSON.stringify({ password }),
      });
      if (!response.ok) {
        const body = await response.json().catch(() => ({}));
        throw new Error(typeof body.detail === "string" ? body.detail : "Could not delete your account. Please try again.");
      }
      const result = await response.json();
      if (result.deleted !== true) throw new Error("Deletion could not be confirmed. Please try again.");
      if (result.storage_cleanup_pending) window.alert("Account removed. Some private storage cleanup requires operator attention. Contact the AttenDx team.");
      onDeleted();
    } catch (reason) {
      setError(reason.message);
    } finally {
      setBusy(false);
    }
  }

  return <section className="account-settings-dialog account-settings-page" aria-labelledby="account-settings-title">
    <h2 id="account-settings-title">{confirming ? "Delete your account?" : "Account settings"}</h2>
    {confirming ? <form onSubmit={submit}>
      <p>This removes your account, active stored uploads, task records and saved reports. Previously emailed copies and provider backups are not recalled.</p>
      <label>Current password<input autoFocus type="password" autoComplete="current-password" value={password} onChange={event => setPassword(event.target.value)} required disabled={busy}/></label>
      {error && <p role="alert">{error}</p>}
      <div className="account-settings-actions">
        <button type="button" className="secondary-button" disabled={busy} onClick={()=>{setConfirming(false);setPassword("");setError("");}}>Cancel</button>
        <button type="submit" className="danger-action" disabled={busy || !password}>{busy ? "Deleting…" : "Delete permanently"}</button>
      </div>
    </form> : <>
      <p>Your profile and workspace preferences.</p>
      <form className="account-profile-form" onSubmit={saveName}>
        <label>Display name<input autoComplete="name" value={name} maxLength={80} required disabled={busy} onChange={event => {setName(event.target.value);setSaved(false);}}/></label>
        <label>Email address<input value={user?.email || ""} readOnly type="email"/></label>
        <small>Your name is used in greetings. Participant records remain separate.</small>
        {error && <p role="alert">{error}</p>}
        {saved && <p role="status">Your name has been saved.</p>}
        <button className="primary-button" disabled={busy || !name.trim() || name.trim() === user?.name}>{busy ? "Saving…" : "Save changes"}</button>
      </form>
      {onAutoReportEmail && <div className="account-profile-form">
        <label style={{display:"flex",alignItems:"center",gap:"10px"}}><input type="checkbox" style={{width:"auto"}} checked={autoReportEmail}
          disabled={emailPreferenceBusy} onChange={event=>onAutoReportEmail(event.target.checked)}/> Send assessment emails</label>
        <small>Applies across your account to report, failure and delay emails. It won’t recall emails already sent or affect sign-in and account security emails.</small>
        {emailPreferenceBusy && <small role="status">Checking or saving this setting…</small>}
        
        {emailPreferenceError && <p role="alert">{emailPreferenceError}</p>}
        {emailPreferenceError && !autoReportEmail && <button type="button" className="text-button" disabled={emailPreferenceBusy}
          onClick={()=>onAutoReportEmail(false)}>Save email opt-out across devices</button>}
      </div>}
      <div className="account-danger-copy"><strong>Delete account</strong><p>Permanently remove your account, files, and reports.</p></div>
      <div className="account-settings-actions">
        <button className="secondary-button" disabled={busy} onClick={onClose}>Close</button>
        <button className="danger-action" disabled={busy} onClick={() => {setError("");setConfirming(true);}}><Trash2 size={16}/> Delete account</button>
      </div>
    </>}
  </section>;
}

import { useState } from "react";

export default function ConsentForm({ participantId, sessionId, analysisType, onAccept, onDecline, onCancel, busy = false, fixedAgeGroup = null, compact = false }) {
  const [age, setAge] = useState(fixedAgeGroup === "minor" ? "under18" : fixedAgeGroup || "");
  const [adultConsent, setAdultConsent] = useState(false);
  const [guardianAcknowledged, setGuardianAcknowledged] = useState(false);
  const [assent, setAssent] = useState("");
  const [declined, setDeclined] = useState(false);
  const minor = age === "under18";
  const canContinue = age === "adult" ? adultConsent : minor && guardianAcknowledged && assent === "yes";
  const consentRecord = { age_group: age === "adult" ? "adult" : "minor", adult_acknowledged: adultConsent, guardian_acknowledged: guardianAcknowledged, child_assent: minor ? (assent || null) : null };

  return <div className="consent-screen guided-consent-screen"><section className="consent-card">
    {!compact && <><img className="consent-logo-image" src="/assets/attendx-logo-symbol.png" alt="" />
    <span className="eyebrow">{analysisType ? "RESEARCH ASSESSMENT" : "ASSESSMENT SESSION"}</span>
    <h1>Participant Information &amp; Consent</h1>
    <p className="consent-greeting">Please review the following information before continuing.</p></>}
    {(participantId || sessionId) && <div className="consent-participant-id">{participantId && <span>Participant ID <strong>{participantId}</strong></span>}{sessionId && <span>Session ID <strong>{sessionId}</strong></span>}</div>}
    {!fixedAgeGroup && <fieldset className="age-choice"><legend>Is the participant 18 years or older?</legend>
      <label><input type="radio" name="participant-age" checked={age === "adult"} onChange={() => {setAge("adult");setAdultConsent(false);setDeclined(false)}}/>Yes, 18 or older</label>
      <label><input type="radio" name="participant-age" checked={minor} onChange={() => {setAge("under18");setGuardianAcknowledged(false);setAssent("");setDeclined(false)}}/>No, under 18</label>
    </fieldset>}
    <div className="consent-copy">
      <details name="participant-info" open><summary>01 — Assessment overview</summary><p>{analysisType === "cognitive" ? "This assessment records performance on the Focus and Rule Shift activities without EEG or MRI." : "You can complete the Focus and Rule Shift activities and attach resting-state EEG and T1-weighted MRI recordings."}</p></details>
      <details name="participant-info"><summary>02 — Research limitations</summary><p>AttenDx is an experimental research platform. Its outputs do not establish an ADHD diagnosis or replace clinical evaluation.</p></details>
      <details name="participant-info"><summary>03 — Data and privacy</summary><p>The platform handles assessment files and behavioral responses.</p><p className="consent-template-note">Assessment files, responses and saved reports are linked to this account. {analysisType === "cognitive" ? "A descriptive cognitive PDF is available after the tasks are completed and saved." : "If report email delivery is configured, the combined descriptive report may be sent to your verified address."}</p></details>
      <details name="participant-info"><summary>04 — Participation</summary><p>Participation is voluntary. The participant may stop at any time.</p></details>
    </div>
    {age === "adult" && <label className="consent-check"><input type="checkbox" checked={adultConsent} onChange={event => setAdultConsent(event.target.checked)}/><span>I have read and understood the information above and voluntarily agree to participate.</span></label>}
    {minor && <div className="minor-acknowledgement">
      <p>Participants under 18 require parent or legal guardian permission. The participant should also understand the activity and be willing to take part.</p>
      <p className="consent-template-note">A parent or guardian should review the form together with the participant.</p>
      <label className="consent-check"><input type="checkbox" checked={guardianAcknowledged} onChange={event => setGuardianAcknowledged(event.target.checked)}/><span>A parent or legal guardian has reviewed this information and given permission for me to participate.</span></label>
      <fieldset className="assent-choice"><legend>Participant assent</legend>
        <label><input type="radio" name="participant-assent" checked={assent === "yes"} onChange={() => {setAssent("yes");setDeclined(false)}}/>I would like to take part.</label>
        <label><input type="radio" name="participant-assent" checked={assent === "no"} onChange={() => {setAssent("no");setDeclined(true)}}/>I do not want to take part.</label>
      </fieldset>
      {declined && <p className="decline-message" role="status">That's okay. The assessment will stop here.</p>}
    </div>}
    
    <div className="consent-actions"><button className="secondary-button" type="button" disabled={busy} onClick={onCancel}>{compact ? "Back" : "Cancel assessment"}</button>{minor && assent === "no" ? <button className="primary-button" type="button" disabled={busy} onClick={() => onDecline?.(consentRecord)}>Stop assessment</button> : <button className="primary-button" type="button" disabled={!canContinue || busy} onClick={() => onAccept?.(consentRecord)}>{busy ? "Saving…" : "Continue"}</button>}</div>
  </section></div>;
}

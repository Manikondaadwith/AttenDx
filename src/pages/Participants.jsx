import { ArrowLeft, ArrowRight, Search, UserRound, UserRoundPlus } from "lucide-react";
import { useMemo, useState } from "react";

function stateLabel(session, modality) {
  const asset = [...(session.assets || [])].reverse().find((item) => item.modality === modality);
  if (!asset) return "Not started";
  if (asset.validation_status === "failed") return "Failed";
  if (["review_required", "received"].includes(asset.validation_status)) return "File received";
  if (asset.validation_status === "passed" && asset.processing_status === "completed") return "Validation passed";
  if (asset.validation_status === "passed") return "Structural checks passed · processing pending";
  return "Uploaded · validation pending";
}

export default function Participants({ participants = [], sessions = [], reports = [], onNewParticipant, onStartSession, onContinueSession }) {
  const [query, setQuery] = useState("");
  const [selectedId, setSelectedId] = useState(null);
  const [expandedSession, setExpandedSession] = useState(null);
  const visible = useMemo(() => participants.filter((item) => item.participant_id.toLowerCase().includes(query.trim().toLowerCase())), [participants, query]);
  const selected = participants.find((item) => item.participant_id === selectedId);
  const participantSessions = sessions.filter((item) => item.participant_id === selectedId);

  if (selected) return <div className="page-content participant-list-page">
    <button className="text-button participants-back" onClick={() => {setSelectedId(null);setExpandedSession(null);}}><ArrowLeft size={15}/> Participants</button>
    <header className="participant-page-heading"><div><span className="eyebrow">PARTICIPANT RECORD</span><h2>{selected.participant_id}</h2><p>Assessment history for this pseudonymous participant.</p></div><button className="primary-button" onClick={() => onStartSession?.(selected.participant_id)}>Start new session <ArrowRight size={15}/></button></header>
    {participantSessions.length ? <section className="participant-session-records">{participantSessions.map((session) => <article className="participant-session-record" key={session.session_id}><div className="participant-session-record-heading"><div><strong>{session.session_id}</strong><small>{new Date(session.session_date).toLocaleString()}</small></div><span className="session-status-pill">{String(session.status).replaceAll("_", " ")}</span><button className="text-button" onClick={() => setExpandedSession(expandedSession === session.session_id ? null : session.session_id)}>{expandedSession === session.session_id ? "Hide details" : "View details"}</button><button className="secondary-button" onClick={() => onContinueSession?.(session)}>{session.behavioral?.status === "completed" ? "Review session" : "Continue assessment"}<ArrowRight size={14}/></button></div>
      {expandedSession === session.session_id && <div className="participant-session-detail-grid"><div><small>Resting-state EEG</small><strong>{stateLabel(session, "eeg")}</strong></div><div><small>T1-weighted MRI</small><strong>{stateLabel(session, "mri")}</strong></div><div><small>Behavioral assessment</small><strong>{session.behavioral?.status === "completed" ? "Completed" : session.behavioral?.status === "incomplete" ? "Incomplete · recorded trials retained" : "Not started"}</strong>{session.behavioral && <small>Focus: {session.behavioral.focus ? "Completed" : "Not completed"} · Rule Shift: {session.behavioral.rule_shift ? "Completed" : "Not completed"}</small>}{session.behavioral?.status === "completed" && <small>Focus {session.behavioral.focus?.attendx_flanker_accuracy_overall == null ? "accuracy unavailable" : `${Math.round(session.behavioral.focus.attendx_flanker_accuracy_overall*100)}% accuracy`} · Rule Shift {session.behavioral.rule_shift?.attendx_dccs_accuracy_overall == null ? "accuracy unavailable" : `${Math.round(session.behavioral.rule_shift.attendx_dccs_accuracy_overall*100)}% accuracy`}</small>}</div><div><small>Consent acknowledgement</small><strong>{session.consent_status === "acknowledged" ? "Recorded" : session.consent_status === "declined" ? "Declined" : "Not recorded"}</strong></div><div><small>Analysis</small><strong>{reports.some((item) => item.assessment_id === session.session_id) ? "Session report available" : "No completed analysis"}</strong></div></div>}
    </article>)}</section> : <section className="participant-empty"><UserRound size={23}/><h3>No sessions yet</h3><p>Start an assessment session for this participant.</p><button className="primary-button" onClick={() => onStartSession?.(selected.participant_id)}>Start new session</button></section>}
  </div>;

  return <div className="page-content participant-list-page">
    <header className="participant-page-heading"><div><span className="eyebrow">RESEARCH RECORDS</span><h2>Participants</h2><p>Manage participant records and their assessment history.</p></div><button className="primary-button" onClick={onNewParticipant}><UserRoundPlus size={16}/> New Participant</button></header>
    <label className="participant-search"><Search size={16}/><input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search Participant ID" aria-label="Search participant IDs"/></label>
    {visible.length ? <div className="research-session-table-wrap"><table className="participants-table"><thead><tr><th>Participant ID</th><th>Date added</th><th>Sessions</th><th>Last session</th><th></th></tr></thead><tbody>{visible.map((participant) => {const dateAdded = Number(participant.created_at) ? new Date(Number(participant.created_at) * 1000) : new Date(participant.created_at);return <tr key={participant.participant_id}><td><strong>{participant.participant_id}</strong></td><td>{Number.isNaN(dateAdded.getTime()) ? "Not recorded" : dateAdded.toLocaleDateString()}</td><td>{participant.session_count} {participant.session_count === 1 ? "session" : "sessions"}</td><td>{participant.latest_session_date ? new Date(participant.latest_session_date).toLocaleDateString() : "—"}</td><td><button className="text-button" onClick={() => setSelectedId(participant.participant_id)}>View participant <ArrowRight size={14}/></button></td></tr>;})}</tbody></table></div> : <section className="participant-empty"><UserRound size={23}/><h3>{query ? "No matching participants" : "No participants yet"}</h3><p>{query ? "Try another Participant ID." : "Create a participant to begin organizing assessment sessions."}</p>{!query && <button className="primary-button" onClick={onNewParticipant}>New Participant</button>}</section>}
  </div>;
}

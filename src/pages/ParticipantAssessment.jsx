import { Activity, ArrowRight, Brain, ClipboardCheck, FileText } from "lucide-react";
import { useEffect, useState } from "react";
import { getAnalysisReadiness } from "../services/participantRepository.js";

const dateLabel = (value) => value ? new Date(value).toLocaleString() : "Not recorded";
function assetState(asset) {
  if (!asset) return "Not started";
  if (asset.validation_status === "failed") return "Validation failed";
  if (asset.processing_status === "failed") return "Processing failed";
  if (asset.processing_status === "processing") return "Processing";
  if (asset.validation_status === "passed" && asset.processing_status === "completed") return "Ready";
  if (asset.validation_status === "passed") return "Validated · processing pending";
  return "Uploaded · validation pending";
}
function TaskMetric({label,value}) { return <span><small>{label}</small><strong>{value ?? "Not available"}</strong></span>; }

export default function ParticipantAssessment({ session, onOpenPage, onNewSession, onAnalysis }) {
  const [readiness, setReadiness] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => {
    let active = true;
    setReadiness(null); setError("");
    getAnalysisReadiness(session.session_id).then((value) => { if (active) setReadiness(value); }).catch((reason) => { if (active) setError(reason.message); });
    return () => { active = false; };
  }, [session.session_id]);
  const latest = (modality) => [...(session.assets || [])].reverse().find((item) => item.modality === modality);
  const behavior = session.behavioral;
  const focus = behavior?.focus;
  const shift = behavior?.rule_shift;
  const taskStatus = behavior?.status === "completed" ? "Completed" : behavior?.status === "incomplete" ? "Incomplete" : "Not started";
  const modalities = [
    { title: "Resting-state EEG", key: "eeg", icon: Activity, asset: latest("eeg"), page: "EEG Upload" },
    { title: "T1-weighted MRI", key: "mri", icon: Brain, asset: latest("mri"), page: "MRI Upload" },
  ];
  return <div className="page-content participant-session-page">
    <header className="participant-session-heading"><div><span className="eyebrow">PARTICIPANT ASSESSMENT</span><h2>Assessment session</h2><p>All files and task measurements below belong to this session.</p></div><button className="secondary-button" onClick={onNewSession}>Start another session</button></header>
    <section className="participant-session-identity"><div><small>Participant ID</small><strong>{session.participant_id}</strong></div><div><small>Session ID</small><strong>{session.session_id}</strong></div><div><small>Session date</small><strong>{dateLabel(session.session_date)}</strong></div><div><small>Current status</small><strong>{session.status.replaceAll("_", " ")}</strong></div></section>
    <section className="participant-input-grid">
      {modalities.map(({title,key,icon:Icon,asset,page}) => <article className="participant-input-card" key={key}><header><span><Icon size={19}/></span><b>{title}</b><em className={assetState(asset)==="Ready"?"ready":"pending"}>{assetState(asset)}</em></header>{asset ? <div className="participant-asset-detail"><strong>{asset.original_filename}</strong><small>{Math.round(asset.size_bytes/1024)} KB · {dateLabel(asset.uploaded_at)}</small><small>Validation: {asset.validation_status} · Processing: {asset.processing_status}</small></div> : <p>No file has been added to this session.</p>}<button className="secondary-button" onClick={() => onOpenPage(page)}>{asset ? "Manage upload" : "Upload file"}<ArrowRight size={15}/></button></article>)}
      <article className="participant-input-card behavior-input-card"><header><span><ClipboardCheck size={19}/></span><b>Behavioral measurements</b><em className={taskStatus==="Completed"?"ready":"pending"}>{taskStatus}</em></header>{behavior ? <div className="behavior-session-metrics"><div><strong>Focus · {focus ? "Completed" : "Incomplete"}</strong>{focus && <><TaskMetric label="Accuracy" value={focus.attendx_flanker_accuracy_overall == null ? "Not available" : `${Math.round(focus.attendx_flanker_accuracy_overall*100)}%`}/><TaskMetric label="Median RT" value={focus.attendx_flanker_median_rt_correct_ms == null ? "Not available" : `${Math.round(focus.attendx_flanker_median_rt_correct_ms)} ms`}/></>}</div><div><strong>Rule Shift · {shift ? "Completed" : "Incomplete"}</strong>{shift && <><TaskMetric label="Accuracy" value={shift.attendx_dccs_accuracy_overall == null ? "Not available" : `${Math.round(shift.attendx_dccs_accuracy_overall*100)}%`}/><TaskMetric label="Median RT" value={shift.attendx_dccs_median_rt_correct_ms == null ? "Not available" : `${Math.round(shift.attendx_dccs_median_rt_correct_ms)} ms`}/></>}</div></div> : <p>No behavioral assessment has been started in this session.</p>}<button className="secondary-button" onClick={() => onOpenPage("Cognitive Assessment")}>{behavior?.status === "completed" ? "View task measurements" : behavior?.status === "incomplete" ? "Continue with a new task run" : "Start behavioral assessment"}<ArrowRight size={15}/></button></article>
    </section>
    <section className="session-analysis-gate"><div><span className="eyebrow">MULTIMODAL ANALYSIS</span><h3>Classification is unavailable</h3><p>{readiness?.message || error || "Checking this session's available inputs…"}</p>{readiness?.missing_requirements?.length > 0 && <ul>{readiness.missing_requirements.map((item) => <li key={item}>{item}</li>)}</ul>}</div><button className="primary-button" disabled={!readiness?.ready || !readiness?.model_available} onClick={onAnalysis}>Run multimodal analysis</button></section>
    <button className="text-button" onClick={onAnalysis}><FileText size={15}/> View Analysis History</button>
  </div>;
}

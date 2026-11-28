import { Activity, ArrowRight, Brain, ClipboardList } from "lucide-react";
import { useEffect, useState } from "react";
import RecordingPreview from "../components/RecordingPreview.jsx";
import UploadPage from "./UploadPage.jsx";
import { getAnalysisReadiness } from "../services/participantRepository.js";
import { recordingStatus } from "../config/evidence.js";
import "./assessmentFlow.css";

function latestInput(session, modality) {
  return [...(session?.assets || [])].reverse().find(asset => asset.modality === modality && asset.upload_status === "uploaded" && asset.size_bytes > 0 && ["passed","received","review_required"].includes(asset.validation_status));
}

export default function Dashboard({ session, onBehavior, onUpload, onRun, onOpenReport, onOpenJob, busy }) {
  const eeg = latestInput(session, "eeg");
  const mri = latestInput(session, "mri");
  const behavior = session?.behavioral?.status === "completed";
  const [selection, setSelection] = useState(null);
  const [readiness, setReadiness] = useState(null);
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);
  const sessionId = session?.session_id;
  const modality = selection?.sessionId === sessionId ? selection?.modality : undefined;
  const job = session?.analysis_job;
  const processing = ["queued","running"].includes(job?.status);
  useEffect(() => {
    let active = true;
    setReadiness(null); setError("");
    if (sessionId && eeg && mri && behavior) getAnalysisReadiness(sessionId)
      .then(value=>{if(active) setReadiness({ sessionId, eegId: eeg.asset_id, mriId: mri.asset_id, completedAt: session.behavioral.completed_at, value });})
      .catch(reason=>{if(active) setError(reason.message);});
    return () => {active=false;};
  }, [sessionId, eeg?.asset_id, mri?.asset_id, session?.behavioral?.completed_at, behavior, attempt]);
  const ready = readiness?.sessionId === sessionId && readiness?.eegId === eeg?.asset_id && readiness?.mriId === mri?.asset_id && readiness?.completedAt === session?.behavioral?.completed_at ? readiness?.value : null;
  const inputs = [
    {key:"eeg", title:"Resting-state EEG", Icon:Activity, asset:eeg},
    {key:"mri", title:"Structural MRI", Icon:Brain, asset:mri},
    {key:"behavior", title:"Cognitive assessment", Icon:ClipboardList},
  ];
  const selected = inputs.find(input => input.key === modality);
  return <div className="flow-dashboard ev-workspace">
    <header className="analysis-intro"><h2>Input measurements</h2><p>{sessionId} · Add recordings and exploratory task measurements in any order.</p></header>
      <div className="ev-workbench">
        <nav aria-label="Analysis inputs" className="ev-inputs">{inputs.map(({key,title,Icon,asset})=><button type="button" key={key} aria-pressed={modality===key} onClick={()=>setSelection({sessionId, modality:key})}><Icon size={21}/><span><strong>{title}</strong><small>{key==="behavior" ? (behavior?"Tasks completed":"Awaiting tasks") : recordingStatus(asset)}</small></span></button>)}</nav>
        <section className="flow-panel ev-input-detail">
          {selected?.key === "behavior" ? <><h2>Focus and Rule Shift</h2><p>Run these exploratory tasks and review response times, accuracy and omissions. Tasks can be used on their own.</p><p>Multimodal classification requires compatible SAAT data and verified NIH Flanker and Card Sort scores. These browser tasks produce descriptive measures only. Compatible import is unavailable.</p><button className="primary-button" onClick={onBehavior}>{behavior?"View task results":"Open cognitive lab"} <ArrowRight size={16}/></button></>
          : selected ? <><h2>{selected.title}</h2><p>{modality==="eeg" ? "The research models use eyes-closed regional spectral features extracted with the training pipeline." : "The research models use derived tissue maps or encoder features with acquisition and participant metadata."} Upload checks cover file structure. Scientific quality control and model feature extraction are pending.</p>
          {selected.asset && <dl className="ev-file-details"><div><dt>Current file</dt><dd>{selected.asset.original_filename}</dd></div><div><dt>File check</dt><dd>{recordingStatus(selected.asset)}</dd></div>{Object.entries(selected.asset.validation_details || {}).filter(([key,value])=>["format","dimensions","voxel_spacing_mm","channel_count","duration_seconds","sampling_rates_hz"].includes(key) && value != null).map(([key,value])=><div key={key}><dt>{key.replaceAll("_"," ")}</dt><dd>{Array.isArray(value)?value.join(" × "):String(value)}</dd></div>)}</dl>}
          {selected.asset?.validation_details?.reason && <p role="status">{selected.asset.validation_details.reason}</p>}
          {selected.asset?.validation_status === "passed" && <RecordingPreview key={selected.asset.asset_id} asset={selected.asset} sessionId={sessionId}/>}
          <UploadPage key={sessionId+modality} modality={modality} assessmentSessionId={sessionId} onUploaded={onUpload}/></>
          : <><h2>Choose a measurement</h2><p>Each input stays linked to this session. A saved recording can be replaced from its measurement view.</p></>}
        </section>
      </div>
      <section className="flow-panel ev-report-gate">
        <div><p className="ev-kicker">Session output</p><h2>Descriptive report</h2><p>Combine available recording previews and task measurements in a saved report. Multimodal inference is unavailable.</p>
        {!(eeg && mri && behavior) && <p>Still needed for the combined report: {[!eeg && "EEG", !mri && "MRI", !behavior && "both tasks"].filter(Boolean).join(", ")}.</p>}
        {error && <p className="upload-error" role="alert">{error} <button className="text-button" onClick={()=>setAttempt(n=>n+1)}>Retry</button></p>}
        {eeg && mri && behavior && !ready && !error && <p role="status">Checking report readiness…</p>}
        {ready && !ready.descriptive_ready && <p role="status">{ready.missing_requirements?.join(", ") || ready.message}</p>}</div>
        <div className="flow-actions">{processing ? <button className="primary-button" onClick={()=>onOpenJob(job)}>View report progress</button> : <button className="primary-button" onClick={onRun} disabled={!ready?.descriptive_ready || busy}>{busy ? "Requesting…" : "Prepare session report"}<ArrowRight size={16}/></button>}
        {job?.report_id && <button className="secondary-button" onClick={()=>onOpenReport(job.report_id)}>View saved report</button>}</div>
      </section>

  </div>;
}

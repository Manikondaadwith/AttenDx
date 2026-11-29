import { pilotAssessmentUrl } from "../services/pilotAssessmentUrl.js";
import Model3Results from "./Model3Results.jsx";
import { downloadVerifiedCognitivePdf } from "../services/participantRepository.js";
import { useEffect, useMemo, useState } from "react";
import { Activity, ArrowLeft, Brain, Download, FileText, Printer, Mail } from "lucide-react";
import { SliceCanvas } from "../components/ReportIllustrations.jsx";
import { ResearchEvidence } from "./EvidenceBrief.jsx";
import "./report.css";
import { getAnalysisJob, getAnalysisReport, cachedAnalysisReport } from "../services/participantRepository.js";

export async function downloadSavedReport(item) {
  const reportId = item.report_id || item.id;
  const response = await fetch(pilotAssessmentUrl(`/api/reports/${encodeURIComponent(reportId)}/pdf`), {
    headers: {Authorization: `Bearer ${localStorage.getItem("attendx-auth-token")}`},
  });
  if (!response.ok) throw new Error("Could not prepare this PDF.");
  const url = URL.createObjectURL(await response.blob());
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = `AttenDx-${reportId}.pdf`;
  document.body.append(anchor);
  anchor.click();
  anchor.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 30_000);
}

export function EEGTimeline({ trace, timelineNote }) {
  const [viewMode, setViewMode] = useState("timeline");
  const rawPoints = trace?.waveform?.points || [];
  const showingWaveform = viewMode === "waveform" && rawPoints.length > 1;
  const points = showingWaveform ? rawPoints : trace?.points || [];
  const duration = showingWaveform ? trace?.waveform?.duration_seconds || 0 : trace?.duration_seconds || 0;
  const chart = useMemo(() => {
    if (points.length < 2 || duration <= 0 || points.some(point => !Number.isFinite(point.t) || !Number.isFinite(point.v))) return null;
    const values = points.map(point => point.v);
    const min = Math.min(...values);
    const max = Math.max(...values);
    const padding = max === min ? Math.max(0.0001, Math.abs(max) * 0.01) : 0;
    const lower = min - padding;
    const upper = max + padding;
    const path = points.map((point, index) =>
      `${index ? "L" : "M"} ${(70 + point.t * 770 / duration).toFixed(1)} ${(222 - (point.v - lower) * 190 / (upper - lower)).toFixed(1)}`
    ).join(" ");
    return { path, ticks: [upper, (upper + lower) / 2, lower] };
  }, [points, duration]);
  const tickLabels = Array.from({ length: 6 }, (_, index) => {
    const seconds = duration * index / 5;
    if (duration <= 15) return `${Number(seconds.toFixed(1))} s`;
    return seconds >= 3600 ? `${Math.floor(seconds / 3600)}:${String(Math.floor(seconds % 3600 / 60)).padStart(2, "0")}` : `${Math.floor(seconds / 60)}:${String(Math.floor(seconds % 60)).padStart(2, "0")}`;
  });
  return <section id="report-eeg" className="analysis-result-card eeg-report-card"><header><span className="report-icon-box"><Activity size={19}/></span><div><h3>EEG signal timeline</h3><p>{showingWaveform ? "RAW FIRST-CHANNEL WAVEFORM · FIRST 10 SECONDS" : "FULL RECORDING · FIRST CHANNEL · WINDOWED RMS"}</p></div><span className="report-data-pill">{trace ? `${trace.channel} · ${points.length} ${showingWaveform ? "samples" : "windows"}` : "PREVIEW UNAVAILABLE"}</span></header>
    {chart ? <><div className="eeg-chart-controls" role="group" aria-label="EEG chart view"><button type="button" className={!showingWaveform ? "active" : ""} aria-pressed={!showingWaveform} onClick={() => setViewMode("timeline")}>Full timeline</button><button type="button" className={showingWaveform ? "active" : ""} aria-pressed={showingWaveform} disabled={rawPoints.length < 2} onClick={() => setViewMode("waveform")}>Raw waveform · 10 sec</button></div><div className="eeg-chart-wrap"><svg className="eeg-timeline-chart" viewBox="0 0 900 290" role="img" aria-label={showingWaveform ? `Raw EEG waveform for the first ${duration.toFixed(1)} seconds` : `EEG first-channel windowed amplitude envelope across ${duration.toFixed(1)} seconds`}>
      {[32, 127, 222].map((y, index) => <g key={y}><path d={`M70 ${y} H840`} className="eeg-chart-gridline"/><text x="55" y={y + 4} textAnchor="end" className="eeg-chart-label">{Number(chart.ticks[index].toPrecision(3))}</text></g>)}
      {tickLabels.map((label, index) => { const x = 70 + index * 154; return <g key={`${label}-${index}`}><path d={`M${x} 32 V222`} className="eeg-chart-gridline eeg-chart-gridline-vertical"/><text x={x} y="252" textAnchor={index === 0 ? "start" : index === 5 ? "end" : "middle"} className="eeg-chart-label">{label}</text></g>; })}
      <path d={chart.path} className="eeg-chart-line"/>
    </svg></div><small>Amplitude unit · {trace.unit || "File units"}. {showingWaveform ? "Downsampled first-channel preview, limited to the first 10 seconds. The plot is vertically scaled for display; no filtering or event detection was applied." : timelineNote || "The envelope shows the centered root mean square (RMS) for each preview window."}</small></> : <div className="eeg-unavailable"><p>{timelineNote || "No decoded EEG samples were available for this recording."}</p></div>}
  </section>;
}

const voxelPlanes = { axial: "Voxel plane XY", coronal: "Voxel plane XZ", sagittal: "Voxel plane YZ" };

function VoxelPlane({ name, center, stack }) {
  const [selected, setSelected] = useState(null);
  const central = stack?.findIndex(slice => slice.slice_index === center.slice_index) ?? -1;
  const position = selected ?? Math.max(0, central);
  const view = stack?.[position] || center;
  const label = voxelPlanes[name] || name;
  return <figure className="mri-view">
    <figcaption>{label}<small>Voxel index {view.slice_index}</small></figcaption>
    <SliceCanvas label={`${label} at voxel index ${view.slice_index}`} slice={view}/>
    {stack?.length > 1 && <label className="ev-slice-control">Browse sampled slices
      <input type="range" min={0} max={stack.length - 1} value={position} aria-label={`${label} sampled slice`}
        aria-valuetext={`Voxel index ${view.slice_index}`} onChange={event => setSelected(Number(event.target.value))}/>
    </label>}
  </figure>;
}

export function MRIIntensityViews({ preview }) {
  if (!preview?.available) return <p>{preview?.reason || "Grayscale MRI views were unavailable for this file."}</p>;
  return <>
    <div className="mri-view-grid">{Object.entries(preview.views || {}).map(([name, view]) =>
      <VoxelPlane key={name} name={name} center={view} stack={preview.slice_stacks?.[name]}/>)}</div>
    <div className="mri-intensity-legend"><span>Lower intensity</span><span className="mri-intensity-gradient"/><span>Higher intensity</span></div>
    <p className="mri-preview-note">{preview.display_note}</p>
  </>;
}

function ConditionAccuracy({ task }) {
  const conditions = task.id === "focus"
    ? [["Matching flankers", task.congruent_accuracy], ["Conflicting flankers", task.incongruent_accuracy]]
    : [["Repeated rule", task.repeat_accuracy], ["Changed rule", task.switch_accuracy]];
  if (!conditions.some(([, value]) => Number.isFinite(value))) return null;
  return <figure className="ev-condition-chart">
    <figcaption>Observed accuracy by condition</figcaption>
    {conditions.map(([label, value]) => <div key={label}>
      <span>{label}</span>{Number.isFinite(value) ? <><meter min={0} max={1} value={value} aria-label={label}/><strong>{Math.round(value * 100)}%</strong></> : <small>Unavailable</small>}
    </div>)}
  </figure>;
}

function BehavioralReport({ behavioral }) {
  const percent = (value) => Number.isFinite(value) ? `${Math.round(value * 100)}%` : "Not available";
  const ms = (value) => Number.isFinite(value) ? `${Math.round(value)} ms` : "Not available";
  return <section id="report-tasks" className="analysis-result-card behavioral-report-card"><header><FileText size={19}/><div><h3>Behavioral task report</h3><p>{behavioral?.status === "completed" ? "Completed" : behavioral?.status || "Not available"}</p></div></header>
    <p>{behavioral?.summary || "No behavioral task measurements were recorded for this session."}</p>
    {!!behavioral?.quality?.interrupted && <p className="behavior-quality-note">The browser recorded an interruption during this assessment.</p>}
    {behavioral?.tasks?.length ? <div className="behavior-task-grid">{behavioral.tasks.map((task) => <article className="behavior-task" key={task.id}>
      <h4>{task.name}</h4><p>{task.plain_language}</p><ConditionAccuracy task={task}/>
      <dl className="behavior-metric-grid">
        <div><dt>Accuracy</dt><dd>{percent(task.accuracy)}</dd></div>
        <div><dt>Typical correct response time</dt><dd>{ms(task.median_correct_rt_ms)}</dd></div>
        {task.id === "focus" ? <>
          <div><dt>Response time difference</dt><dd>{ms(task.congruency_rt_cost_ms)}</dd></div>
        </> : <>
          <div><dt>Rule-change response time difference</dt><dd>{ms(task.switch_cost_ms)}</dd></div><div><dt>Perseverative responses</dt><dd>{Number.isFinite(task.perseverative_error_count) ? task.perseverative_error_count : "Not available"}</dd></div>
        </>}
        <div><dt>Omitted responses</dt><dd>{Number.isFinite(task.omission_count) ? task.omission_count : "Not available"}</dd></div><div><dt>Scored trials</dt><dd>{Number.isFinite(task.scored_trial_count) ? task.scored_trial_count : "Not available"}</dd></div>
      </dl>
      {!!task.quality_flags?.length && <p className="behavior-quality-note">Some measures could not be calculated reliably: {task.quality_flags.join(", ").replaceAll("_", " ")}.</p>}
    </article>)}</div> : <p>No task results were available. Complete the behavioral activities to add their results.</p>}
  </section>;
}

export function emailStatusLabel(status) {
  return { pending: "Email queued", sending: "Sending email", sent: "Email sent", failed: "Email could not be sent", delivery_uncertain: "Delivery unconfirmed. Check your inbox." }[status];
}

function AcquiredData({ report }) {
  return <>
    <EEGTimeline trace={report.eeg?.timeline} timelineNote={report.eeg?.timeline_note}/>
    <section id="report-mri" className="analysis-result-card mri-report-card"><header><span className="report-icon-box"><Brain size={19}/></span><div><h3>MRI intensity views</h3><p>{report.mri?.filename}</p></div></header>
      <p>{report.mri?.plain_language}</p><MRIIntensityViews preview={report.mri?.intensity_preview}/>
      <dl className="analysis-metadata-list">{Object.entries(report.mri?.metadata || {}).filter(([key]) => ["format", "dimensions", "voxel_spacing_mm", "orientation_metadata", "structural_checks"].includes(key)).map(([key, value]) => <div key={key}><dt>{key.replaceAll("_", " ")}</dt><dd>{Array.isArray(value) ? value.join(" × ") : String(value)}</dd></div>)}</dl>
    </section>
  </>;
}

export default function Analysis({ reportId, onOpenSession, onBack, onReportLoaded }) {
  const [item, setItem] = useState(()=>cachedAnalysisReport(reportId));
  const [downloading, setDownloading] = useState(false);
  const [downloadError, setDownloadError] = useState("");
  async function download() {
    if (!item || downloading) return;
    setDownloading(true);
    setDownloadError("");
    try { await downloadSavedReport(item); }
    catch (reason) { setDownloadError(reason.message || "Could not download this PDF."); }
    finally { setDownloading(false); }
  }
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let active = true;
    setItem(cachedAnalysisReport(reportId));
    setError("");
    if (reportId) {
      getAnalysisReport(reportId).then(value => {
        if (active) setItem(value);
      }).catch(reason => { if (active) {setItem(null);onReportLoaded?.(null);setError(reason.message || "The report is unavailable.");} });
    }
    return () => { active = false; };
  }, [reportId, attempt]);
  useEffect(() => {
    if (item && (item.report_id || item.id) === reportId) onReportLoaded?.(item);
  }, [item, reportId, onReportLoaded]);

  const jobId = item?.job_id;
  const pendingEmail = ["pending", "sending"].includes(item?.email_status);
  useEffect(() => {
    if (!jobId || !pendingEmail) return;
    let active = true;
    let timer;
    async function syncDelivery() {
      try {
        const job = await getAnalysisJob(jobId);
        if (!active) return;
        setItem(current => current?.job_id === jobId && current.email_status !== job.email_status
          ? { ...current, email_status: job.email_status } : current);
        if (["sent", "failed"].includes(job.email_status)) return;
      } catch { /* The next check can recover a temporary connection failure. */ }
      if (active) timer = setTimeout(syncDelivery, 15000);
    }
    timer = setTimeout(syncDelivery, 4000);
    return () => { active = false; clearTimeout(timer); };
  }, [jobId, pendingEmail]);

  const goBack = onBack || onOpenSession;
  const returnText = onBack ? "Analysis History" : "Assessment workspace";
  if (!reportId || error) return <div className="page-content"><section className="analysis-unavailable-card">
    <FileText size={22}/><h2>{error ? "Couldn’t open this report" : "Select a saved report"}</h2>
    {error && <p role="alert">{error}</p>}
    {error && <button className="primary-button" onClick={() => setAttempt(v => v + 1)}>Retry</button>}
    {goBack && <button className="secondary-button" onClick={goBack}>{returnText}</button>}
  </section></div>;
  if (!item || (item.report_id || item.id) !== reportId) return <div className="page-content workspace-loading" role="status">Opening your report…</div>;

  const report = item.report || {};
  const date = new Date(item.created_at).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
  const emailStatus = emailStatusLabel(item.email_status);
  // The detailed Model 3 results presentation is a separate feature.
  if (report.report_type === "amfn_model3") return <Model3Results item={item} download={download}
    downloading={downloading} downloadError={downloadError} onBack={goBack}
    downloadCognitive={report.cognitive_pdf_reference?.source_id ? ()=>downloadVerifiedCognitivePdf(item.assessment_id,report.cognitive_pdf_reference.source_id).catch(reason=>setDownloadError(reason.message)) : undefined}/>;
  return <div className="page-content exploratory-analysis-page rv-page">
    <header className="rv-cover">
      <div className="rv-cover-copy"><p className="rv-date">Research use only · {date}</p><h2>Session evidence</h2><p>Descriptive measurements · Inference unavailable</p>
        <p className="rv-ids">Participant {item.participant_id} <span>·</span> Session {item.assessment_id}</p>
      </div>
      <div className="rv-exports"><button className="secondary-button" onClick={download} disabled={downloading}><Download size={15}/> {downloading ? "Preparing PDF…" : "Download PDF"}</button><button className="secondary-button" onClick={() => window.print()}><Printer size={15}/> Print page</button></div>
    </header>
    {downloadError && <p className="upload-error" role="alert">{downloadError}</p>}
    <div className="rv-filebar" aria-label="Assessment inputs">
      <div><Activity size={17}/><span><small>EEG recording</small><strong>{report.eeg?.filename || "Unavailable"}</strong></span></div>
      <div><Brain size={17}/><span><small>MRI volume</small><strong>{report.mri?.filename || "Unavailable"}</strong></span></div>
      <div><FileText size={17}/><span><small>Behavioral assessment</small><strong>{report.behavioral?.tasks?.length ? report.behavioral.tasks.map(task => task.id === "focus" ? "Focus" : task.id === "rule_shift" ? "Rule Shift" : task.name).join(" + ") : "No recorded tasks"}</strong></span></div>
    </div>
    <nav className="ev-report-nav" aria-label="Report sections">
      <a href="#report-overview">Overview</a><a href="#report-eeg">EEG</a><a href="#report-mri">MRI</a><a href="#report-tasks">Tasks</a>
    </nav>
    <section id="report-overview" className="ev-section">
      <p className="ev-kicker">Executive overview</p><h2>What this session contains</h2>
      <p>Recording previews and exploratory task measurements are shown wherever the session contains them. A classifier score and decision are unavailable. File checks cover structure and scientific quality control is pending.</p>
      <dl className="ev-file-details">{["eeg","mri"].map(modality=><div key={modality}><dt>{modality.toUpperCase()} file check</dt><dd>{report[modality]?.validation_status === "passed" ? "Structure checked" : report[modality]?.filename ? "Requires review" : "Unavailable"}</dd></div>)}</dl>
      {emailStatus && <p role="status"><Mail size={15}/> {emailStatus}</p>}
    </section>
    <AcquiredData report={report}/>
    <BehavioralReport behavioral={report.behavioral}/>
    <details className="rv-source ev-details"><summary>How to read the evidence</summary><p>The EEG view displays samples or an amplitude envelope from one channel. MRI slices show grayscale image intensity. Focus and Rule Shift describe responses during the browser tasks. Verified HBN SAAT and NIH measures are required for the frozen behavioral classifiers.</p></details>
    <details className="rv-source ev-details"><summary>Frozen HBN research and architecture</summary><ResearchEvidence includeDemo={false}/></details>
    {goBack && <button className="secondary-button analysis-back-button" onClick={goBack}><ArrowLeft size={15}/>{returnText}</button>}
  </div>;
}

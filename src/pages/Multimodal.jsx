import { useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import { Activity, Brain, Scan, ArrowDown, ArrowLeft, ArrowRight, ArrowUpRight, Check, ChevronRight, FileText, Upload } from "lucide-react";
import { EEGArt, MRIArt, CognitiveArt } from "../components/MultimodalArt.jsx";
import ReportDeliveryNote from "../components/ReportDeliveryNote.jsx";
import { analysisStatusLabel } from "../services/reportDeliveryState.js";
import ConvergenceSculpture from "../components/ConvergenceSculpture.jsx";
import { uploadResearchFileWithProgress } from "../api.js";
import { usesVercelGateway } from "../services/apiUrl.js";
// ATTENDX_ORIGINAL_SOURCE_V1
import {
  verifyCognitivePdf, selectCognitiveHistory, downloadVerifiedCognitivePdf, abandonMultimodal, beginMultimodal, getMultimodal, cachedMultimodal, freshMultimodal, rememberMultimodal, retryMultimodalEmail, saveMultimodalDetails,
} from "../services/participantRepository.js";
import { cognitiveAccepted, cognitivePhases, intakeError, pdfSize, sourceDate, uniqueHistorySources } from "./cognitiveIntake.js";
import { analysisVisual, collectionStage, reportHref, autoAnalysisDecision } from "./multimodalState.js";
import { recordingSlots, addRecordingFiles, recordingBundle } from "./recordingBundle.js";
import "./multimodal.css";

const fileStages = {
  eeg: { kicker:"EEG · Brain activity", title:"The rhythm within.", description:"Begin by uploading a resting-state EEG recording to add electrical brain activity to your analysis.", art:EEGArt, name:"EEG" },
  mri: { kicker:"MRI · Brain structure", title:"A closer look within.", description:"Next, add a structural brain MRI scan to complement your EEG recording.", art:MRIArt, name:"MRI" },
};
const cognitionChoices = [
  { kind:"task", title:"Perform assessment", subtitle:usesVercelGateway
    ? "Complete the cognitive tasks and continue to your multimodal analysis."
    : "Start a new attention and cognitive performance assessment." },
  { kind:"import", title:"Import a report", subtitle:"Already have an AttenDx cognitive assessment PDF? Upload it here." },
  { kind:"history", title:"Use analysis history", subtitle:"Select a compatible cognitive assessment from your previous analyses." },
];
const jobCopy = {
  queued: ["Queued", "Your analysis is queued.", "Your request is saved. You can continue using AttenDx."],
  running: ["In progress", "Your analysis is running.", "You can continue using AttenDx while it runs."],
  preparing: ["Preparing measurements", "Preparing your measurements.", "You can continue using AttenDx while your inputs are prepared."],
  validating: ["Validation", "Checking scientific inputs.", "AttenDx is verifying the saved measurements and scientific runtime."],
  preprocessing_eeg: ["EEG preprocessing", "Preparing the EEG recording.", "AttenDx is checking usable resting-state intervals and extracting spectral features."],
  preprocessing_mri: ["MRI preprocessing", "Preparing the MRI scan.", "AttenDx is generating the gray-matter representation."],
  processing_behavior: ["Behavioral processing", "Checking cognitive measurements.", "AttenDx is applying the frozen behavioral feature transformations."],
  feature_validation: ["Feature validation", "Checking extracted features.", "AttenDx is verifying the input shapes for Model 3."],
  fusion: ["Multimodal fusion", "Bringing the perspectives together.", "AMFN is evaluating the saved inputs. Browser-task inputs are experimental proxies."],
  report: ["Report generation", "Preparing your report.", "Your report will appear here and in Analysis history when it is saved."],
  complete: ["", "Your report is ready.", "Your multimodal analysis is complete."],
  failed: ["", "Your analysis needs attention.", "Your saved measurements are still available."],
  cancelled: ["", "Your analysis was cancelled.", "Your saved measurements are still available."],
};

function MultimodalAction({ children, type = "button", onClick, disabled, describedBy }) {
  return <button className="amfn-action" type={type} onClick={onClick} disabled={disabled} aria-describedby={describedBy}>
    {children}<span aria-hidden="true"><ArrowRight size={16}/></span>
  </button>;
}

function Back({ onClick, children = "Back", disabled }) {
  return <button type="button" className="amfn-link" onClick={onClick} disabled={disabled}><ArrowLeft size={15} aria-hidden="true"/>{children}</button>;
}

const modalities = [["eeg","EEG",Activity],["mri","MRI",Scan],["cognition","Cognition",Brain]];

function ModalityJourney({ stage, data }) {
  const current = stage.startsWith("cognition") ? "cognition" : stage;
  const saved = new Set(stage==="details" ? [] : data?.assets.map(asset=>asset.modality));
  if (stage!=="details" && data?.cognition_compatible) saved.add("cognition");

  return <ol className="amfn-journey" aria-label="Modality journey">
    {modalities.map(([key,label,Icon])=>{
      const complete = saved.has(key);
      const active = current===key;
      return <li key={key} data-state={complete ? "completed" : active ? "active" : "upcoming"} aria-current={active ? "step" : undefined}>
        <span className="amfn-journey-icon">{complete ? <Check size={18} aria-hidden="true"/> : <Icon size={18} aria-hidden="true"/>}</span>
        <span>{label}</span>
        <span className="amfn-visually-hidden">{complete ? " · Saved" : active ? " · In progress" : " · Upcoming"}</span>
      </li>;
    })}
  </ol>;
}

function DetailsForm({ previous, onSave, busy, heading, autoReportEmail }) {
  const [fields, setFields] = useState(() => ({
    subject:previous?.subject || "", age:previous?.age ?? "", sex_male:previous?.sex_male ?? "", use:previous?.use ?? "unspecified",
    adult_permission:false, guardian_permission:false, assent:false, authorized_use:false,
    pdf_email_authorized:previous?.pdf_email_authorized === true,
  }));
  const minor = fields.age !== "" && Number(fields.age) < 18;
  const canRequestPdfDelivery = autoReportEmail && Boolean(fields.subject) && fields.age !== "";
  const canRecordOwnPdfPermission = canRequestPdfDelivery && fields.subject === "self" && !minor && fields.use !== "existing";
  const requiresAuthorization = fields.subject === "other" || minor || fields.use === "existing";
  const valid = fields.subject && fields.age !== "" && Number(fields.age) >= 0 && Number(fields.age) <= 120
    && fields.sex_male !== "" && (minor ? fields.guardian_permission && fields.assent : fields.adult_permission)
    && (!requiresAuthorization || fields.authorized_use);

  function setField(name, value) {
    setFields(previous => ["subject","age"].includes(name)
      ? { ...previous, [name]:value, adult_permission:false, guardian_permission:false, assent:false, authorized_use:false, pdf_email_authorized:false }
      : { ...previous, [name]:value });
  }
  const permission = (name, label) => <label className="amfn-check">
    <input type="checkbox" checked={fields[name]} onChange={event => setField(name,event.target.checked)}/>
    <span>{label}</span>
  </label>;

  return <form onSubmit={event => {
    event.preventDefault();
    if (!valid || busy) return;
    const {pdf_email_authorized, ...details} = fields;
    const delivery = canRequestPdfDelivery
      ? (pdf_email_authorized ? {pdf_email_authorized:true, ...(canRecordOwnPdfPermission ? {use:"new"} : {})}
        : previous?.pdf_email_authorized === true ? {pdf_email_authorized:false} : {})
      : {};
    onSave({ ...details, ...delivery, age:Number(fields.age), sex_male:Number(fields.sex_male), auto_report_email:autoReportEmail });
  }}>
    <h2 ref={heading} tabIndex={-1}>A few details.</h2>
    <p className="amfn-description">Before combining EEG, MRI and cognitive measurements, tell us about the individual being assessed.</p>
    <fieldset className="amfn-fields" disabled={busy}>
      <legend className="amfn-visually-hidden">Assessment details</legend>
      <div className="amfn-subjects">
        {[["self","Myself","My own measurements."],["other","Someone else","Authorized assessment."]].map(([value,title,copy]) =>
          <label key={value} className="amfn-subject">
            <input type="radio" name="assessed-individual" value={value} checked={fields.subject===value} onChange={() => setField("subject",value)} required/>
            <span><strong>{title}</strong><small>{copy}</small></span>
          </label>)}
      </div>
      <div className="amfn-pair">
        <label>Age at assessment <span>(years)</span>
          <input required type="number" inputMode="decimal" min="0" max="120" step="any" placeholder="e.g. 18"
            value={fields.age} onChange={event=>setField("age",event.target.value)}/>
        </label>
        <label>Sex in source record
          <select required value={fields.sex_male} onChange={event=>setField("sex_male",event.target.value)}>
            <option value="">Select</option><option value="0">Female</option><option value="1">Male</option>
          </select>
        </label>
      </div>
      <div className="amfn-permission">
        <h3>Permission to proceed</h3>
        <p>AttenDx stores assessment files and task results with this analysis for research use. Participation is voluntary.</p>
        <details>
          <summary>Read consent and data information <ArrowDown size={13} aria-hidden="true"/></summary>
          <p>Follow the approved consent or data-use procedure that applies to your project and keep its records separately. This form records your confirmation. Participants can stop at any time. Research outputs do not establish a diagnosis.</p>
          <p>Recordings and task measurements are stored with this account. Private report explanations stay within AttenDx and do not send participant measurements to the external chat provider. If notifications are on in Account Settings, your verified address receives a report notification when delivery is available. PDF email requires separate authorization for the exact recipient and records. When that authorization is not verified, email only contains a secure report link.</p>
        </details>
        {minor ? <>
          {permission("guardian_permission","A parent or legal guardian gave permission under the applicable procedure.")}
          {permission("assent","The participant agreed to take part.")}
        </> : permission("adult_permission",fields.subject==="self"
          ? "I have read the information and agree to use my measurements, including any previously collected data."
          : "The participant’s permission is documented for this use.")}
        {requiresAuthorization && permission("authorized_use",fields.use==="existing"
          ? "The research authorization covers reuse of these measurements."
          : "I am authorized to use these measurements for this assessment, including any previously collected data.")}
        {canRequestPdfDelivery && permission("pdf_email_authorized", canRecordOwnPdfPermission
          ? "These are my own recordings newly collected for this assessment, and I authorize emailing both assessment PDFs to my verified account address. Restricted sources still require separate approval."
          : "Request both assessment PDFs at my verified account address. This request is not permission to send them. AttenDx uses a secure sign-in link unless recipient and document-delivery authorization are independently verified.")}
      </div>
    </fieldset>
    <MultimodalAction type="submit" disabled={!valid || busy}>{busy ? "Saving…" : "Continue"}</MultimodalAction>
  </form>;
}

function FileDrop({ name, accepts, onFile, disabled, multiple=false, replacement=false }) {
  const input = useRef(null);
  const label = useId();
  const [over, setOver] = useState(false);
  return <div className="amfn-drop" data-dragging={over} aria-busy={disabled} onDragOver={event => {
    event.preventDefault(); if (!disabled) setOver(true);
  }} onDragLeave={event => { if (!event.currentTarget.contains(event.relatedTarget)) setOver(false); }} onDrop={event => {
    event.preventDefault(); setOver(false);
    const file = multiple ? Array.from(event.dataTransfer.files) : event.dataTransfer.files[0];
    if (!disabled && file) onFile(file);
  }}>
    <Upload size={19} strokeWidth={1.5} aria-hidden="true"/>
    <p id={label}>Drop your {name} {multiple ? "files" : "file"} here</p>
    <button type="button" className="amfn-browse" disabled={disabled} aria-label={replacement?`Replace ${name} file`:`Browse ${name} files`} onClick={()=>input.current.click()}>{replacement?"Replace file":"Browse files"}</button>
    <input ref={input} multiple={multiple} type="file" accept={accepts.join(",")} aria-labelledby={label} hidden onChange={event => {
      const file = multiple ? Array.from(event.target.files) : event.target.files[0];
      event.target.value = "";
      if (file) onFile(file);
    }}/>
  </div>;
}

function RecordingBundlePicker({ stage, onUpload, disabled }) {
  const [selected, setSelected] = useState({});
  const [problem, setProblem] = useState("");
  const slots = recordingSlots(stage);
  const bundle = recordingBundle(stage, selected);
  function choose(files, slot = null) {
    if (disabled || !files.length) return;
    try { setSelected(addRecordingFiles(stage, selected, files, slot)); setProblem(""); }
    catch (error) { setProblem(error.message); }
  }
  return <div className="amfn-recording-bundle">
    <FileDrop name={stage === "eeg" ? "EEG recording and sidecars" : "MRI recording and metadata"}
      accepts={slots.flatMap(slot=>slot.accepts.split(","))} multiple onFile={choose} disabled={disabled}/>
    <p className="amfn-helper">Add all files together or browse for each file separately. Nothing is uploaded until you select Upload and check.</p>
    {slots.map(slot=><div className="amfn-recording-slot" key={slot.key}>
      <label className="amfn-recording-label">
        <strong>{slot.label}</strong>
        <small>{slot.required ? "Required" : "Only if the SET stores samples in an external FDT"}</small>
        <input type="file" accept={slot.accepts} disabled={disabled} onChange={event=>{
          const files=Array.from(event.target.files || []); event.target.value=""; choose(files,slot.key);
        }}/>
      </label>
      {selected[slot.key] && <div className="amfn-recording-selected">
        <span title={selected[slot.key].name}><Check size={14} aria-hidden="true"/> {selected[slot.key].name}</span>
        <button className="amfn-link" type="button" disabled={disabled} onClick={()=>{
          setSelected(previous=>{ const next={...previous}; delete next[slot.key]; return next; }); setProblem("");
        }} aria-label={`Remove ${slot.label}`}>Remove</button>
      </div>}
    </div>)}
    {stage === "eeg" && <p className="amfn-helper">Include the matching FDT if the SET references one. Do not rename or substitute metadata from another recording. The server checks the actual FDT reference and signal compatibility.</p>}
    {problem && <p role="alert" className="amfn-error">{problem}</p>}
    {bundle.message && <p className="amfn-helper" role="status">{bundle.message}</p>}
    <MultimodalAction disabled={disabled || !!problem || !bundle.files} onClick={()=>onUpload(bundle.files)}>Upload and check {stage.toUpperCase()}</MultimodalAction>
  </div>;
}

function Recording({ stage, data, heading, busy, checking, accepted, progress, onUpload, onBack, onKeep }) {
  const spec = fileStages[stage];
  const Art = spec.art;
  const previous = data.assets.find(asset=>asset.modality===stage);
  return <>
    <div className="amfn-art"><Art checking={checking}/></div>
    <p className="amfn-kicker">{spec.kicker}</p>
    <h2 ref={heading} tabIndex={-1}>{spec.title}</h2>
    <p className="amfn-description">{spec.description}</p>
    <RecordingBundlePicker key={stage} stage={stage} onUpload={onUpload} disabled={busy || accepted}/>
    <p className="amfn-formats">{stage==="eeg"?"SET + channels.tsv · Include FDT if referenced":"T1 NIfTI + acquisition JSON"} <span>Up to 200 MB</span></p>
    {busy && <div className="amfn-file-status" role="status"><span>{({starting:"Opening secure upload…",transferring:`Uploading recording… ${progress.percent}%`,checking:"Checking recording structure…",authorizing:"Verifying assessment permission…",validating:"Checking recording structure and sidecars…",storing:"Saving and verifying private recording…",linking:"Linking recording to assessment…",complete:"Opening next step…"})[progress.phase] || "Checking recording…"}</span>{progress.phase==="transferring" && <progress max="100" value={progress.percent} aria-label="Recording upload progress"/>}</div>}
    {accepted && <p className="amfn-file-status" role="status"><Check size={16} aria-hidden="true"/> Recording accepted for collection. AMFN compatibility requires additional checks.</p>}
    {previous && !accepted && !busy && <p className="amfn-file-status" title={previous.original_filename}>Saved file: {previous.original_filename}</p>}
    <div className="amfn-actions">
      <Back onClick={onBack} disabled={busy || accepted}/>
      {previous && !accepted && <button className="amfn-link" type="button" onClick={onKeep} disabled={busy}>Keep saved file <ArrowRight size={14}/></button>}
    </div>
  </>;
}

// ATTENDX_AUTO_ANALYSIS_V1
const cognitiveSourceLabels = {
  standalone:"Standalone cognitive assessment",
  multimodal_browser:"Cognitive assessment from a multimodal analysis",
  verified_import:"Verified imported cognitive assessment",
};

function Cognitive({ stage, data, heading, onChoose, onBack, onPdf, onSelectHistory, onDownloadVerified, onReturn,
  onCancelIntake, intake, intakeWorking, busy, historyLoading }) {
  const [selectedId, setSelectedId] = useState("");
  const rows = uniqueHistorySources(data.history);
  const chooseSource = rows.find(row => row.source_id === selectedId &&
    (!row.compatibility || ["eligible","confirmation_required"].includes(row.compatibility)));
  if (stage === "cognition_import" || stage === "cognition_history") {
    const importing = stage === "cognition_import";
    const waiting = intakeWorking && !intake;
    const checking = intake && !["rejected", "accepted"].includes(intake.phase);
    return <>
      <div className="amfn-art amfn-art-small"><CognitiveArt kind={importing ? "import" : "history"}/></div>
      <p className="amfn-kicker">Cognition · Attention &amp; performance</p>
      <h2 ref={heading} tabIndex={-1}>{importing ? "Import a cognitive report." : "Choose from Analysis History."}</h2>
      {data.focus_unfinished && <p className="amfn-helper">Your unfinished cognitive assessment remains saved in AttenDx Focus.</p>}
      {waiting && <p className="amfn-helper" role="status">Finishing the previous check before you can choose again…</p>}
      {importing ? <>
        <p className="amfn-description">Choose an authorized cognitive PDF for these recordings.</p>
        {intake?.file && <div className="amfn-cognitive-file" data-state={intake.phase}>
          <FileText size={22} aria-hidden="true"/>
          <div><strong>{intake.file.name}</strong><p>{pdfSize(intake.file.size)} · PDF</p></div>
          <p className="amfn-cognitive-state" role={intake.error?"alert":"status"}>
            {checking && <span className="amfn-indeterminate" aria-hidden="true"/>}
            {cognitivePhases[intake.phase]}{intake.error ? `: ${intake.error}` : "…"}
          </p>
          {intake.phase === "rejected" && <button type="button" className="amfn-link" disabled={busy||intakeWorking} onClick={()=>onPdf(intake.file)}>Try again</button>}
        </div>}
        {!checking && <FileDrop name="PDF" accepts={[".pdf"]} onFile={onPdf} disabled={busy||intakeWorking} replacement={Boolean(intake?.file)}/>}
      </> : historyLoading ? <p className="amfn-description" role="status">Checking saved assessments…</p>
        : !rows.length || !rows.some(row => !row.compatibility || ["eligible","confirmation_required"].includes(row.compatibility)) ? <>
          <p className="amfn-description">No compatible cognitive assessments were found.</p>
          {data.history_reason && <p className="amfn-helper">{data.history_reason}</p>}
          {!rows.length && <div className="amfn-actions">
            <button type="button" className="amfn-link" disabled={busy||intakeWorking} onClick={()=>onChoose("import")}>Import a verified cognitive PDF</button>
            <button type="button" className="amfn-link" disabled={busy||intakeWorking} onClick={()=>onChoose("task")}>Perform assessment</button>
          </div>}
        </> : <p className="amfn-description">Select the cognitive measurements you want to use with these recordings.</p>}
      {!importing && !historyLoading && rows.length > 0 && <fieldset className="amfn-history-options" disabled={busy||intakeWorking}>
        <legend className="amfn-visually-hidden">Saved cognitive assessments</legend>
        {rows.map(record => {
          const canSelect = !record.compatibility || ["eligible","confirmation_required"].includes(record.compatibility);
          const label = cognitiveSourceLabels[record.source_category] || (record.source_kind==="browser" ? "Browser cognitive assessment" : "Verified cognitive assessment");
          const compatibility = record.requires_confirmation || record.compatibility==="confirmation_required" ? "Original age and participant confirmation required"
            : canSelect ? "Compatible with this analysis" : record.compatibility_reason || "Not compatible with this analysis";
          return <div className="amfn-history-option" key={record.source_id} data-selected={selectedId===record.source_id}>
            <label><input type="radio" name="cognitive-source" value={record.source_id} disabled={!canSelect} checked={selectedId===record.source_id}
              onChange={()=>setSelectedId(record.source_id)}/>
              <span><strong>{label}</strong><small>{[sourceDate(record.assessment_date),record.assessment_id,
                Number.isFinite(record.recorded_age) && `Recorded age ${record.recorded_age}`].filter(Boolean).join(" · ")}</small>
                <small>{compatibility} · {record.pdf_available ? "PDF available" : "PDF unavailable"}</small>
                {record.origin_report_ids?.length > 0 && <small>Used in {record.origin_report_ids.length} saved {record.origin_report_ids.length===1?"report":"reports"}</small>}
              </span>
            </label>
            {record.pdf_available && <button type="button" className="amfn-link" onClick={()=>onDownloadVerified(record.source_id)}>Download cognitive PDF<span className="amfn-visually-hidden"> for {record.assessment_id || sourceDate(record.assessment_date)}</span></button>}
          </div>;
        })}
      </fieldset>}
      {!importing && intake && <p className="amfn-helper" role={intake.error?"alert":"status"}>{intake.error || cognitivePhases[intake.phase]}</p>}
      <div className="amfn-actions">
        <Back onClick={onBack}>{checking?"Cancel and go back":"Back"}</Back>
        {checking && <button type="button" className="amfn-link" onClick={onCancelIntake}>Cancel check</button>}
        {!importing && <MultimodalAction onClick={()=>onSelectHistory(chooseSource)} disabled={!chooseSource || busy || historyLoading || intakeWorking}>Use Selected Assessment</MultimodalAction>}
      </div>
    </>;
  }
  return <>
    <p className="amfn-kicker">Cognition · Attention &amp; performance</p>
    <h2 ref={heading} tabIndex={-1}>Complete the picture.</h2>
    <p className="amfn-description">Choose how to include cognitive measurements in your analysis.</p>
    <div className="amfn-cognitive-choices">
      {cognitionChoices.map(choice=><button type="button" key={choice.kind} disabled={busy || (historyLoading && choice.kind!=="task")} onClick={()=>onChoose(choice.kind)}>
        <CognitiveArt kind={choice.kind}/>
        <span><strong>{choice.kind==="task" && data.focus_unfinished?"Continue assessment":choice.title}</strong>
          <small>{choice.kind==="task" && data.focus_unfinished?"Resume your unfinished cognitive assessment.":choice.subtitle}</small></span>
        <ChevronRight size={16} aria-hidden="true"/>
      </button>)}
    </div>
    <div className="amfn-actions"><Back onClick={onBack} disabled={busy}/>
      {(data.cognition_recorded || data.cognition_compatible) && <button className="amfn-link" type="button" onClick={onReturn}>View analysis status <ArrowRight size={14} aria-hidden="true"/></button>}
    </div>
  </>;
}

function Convergence({ visual, data, job, heading, onEdit, onChooseCognition, onStart, onHistory, onStartNew, onRetry, busy, jobError, onOpenReport }) {
  const completed = visual === "complete";
  const editing = ["failed", "cancelled"].includes(visual);
  const mesh = ["queued","running","failed","cancelled"].includes(visual) ? "ready" : visual;
  const [kicker,baseTitle,baseCopy] = jobCopy[visual === "preparing" || visual === "running" ? job?.phase : visual] || jobCopy[visual] || [
    "", "Everything comes together.", data.cognition_compatible ? "Your measurements are saved."
      : "Your recordings and descriptive cognitive measurements are saved.",
  ];
  const unusuallyDelayed = ["queued","running"].includes(job?.status) && job?.processing_status === "delayed";
  const workerInterrupted = ["queued","running"].includes(job?.status) && job?.processing_status === "interrupted";
  const title = unusuallyDelayed || workerInterrupted ? analysisStatusLabel(job) : baseTitle;
  const copy = workerInterrupted ? "The analysis stopped reporting progress. Your inputs are saved; check back here for updates."
    : unusuallyDelayed ? "The analysis is taking longer than expected. Your request is saved and isn’t marked failed." : baseCopy;
  return <>
    <section className="amfn-convergence">
      <ConvergenceSculpture state={mesh}/>
      {!completed && <ul className="amfn-legend" aria-label="Illustrated modalities">
        <li>EEG</li><li>MRI</li><li>Cognition</li>
      </ul>}
      <div role="status" aria-live="polite" className="amfn-convergence-copy">
        {kicker && <p className="amfn-kicker">{kicker}</p>}
        <h2 ref={heading} tabIndex={-1}>{title}</h2>
        <p>{copy}</p>
        {jobError && <p className="amfn-error">{jobError}</p>}
        {(visual === "failed" || visual === "cancelled") && job?.error && <p className="amfn-error">{job.error}</p>}
      </div>
      {completed ? <div className="amfn-finished">
        <a className="amfn-action" href={reportHref(job.report_id)} onClick={event=>{if(!event.ctrlKey&&!event.metaKey&&!event.shiftKey&&!event.altKey&&event.button===0&&onOpenReport){event.preventDefault();onOpenReport(job.report_id);}}}>View report<span><ArrowUpRight size={16} aria-hidden="true"/></span></a>
        <button type="button" className="amfn-link" onClick={onHistory}>Analysis history <ArrowRight size={15} aria-hidden="true"/></button>
        <button type="button" className="amfn-link" onClick={onStartNew}>Start new analysis <ArrowRight size={15} aria-hidden="true"/></button>
      </div> : editing && <div className="amfn-ready">
        {!data.can_begin && <p className="amfn-blockers" id="amfn-readiness">{data.blockers.join(" ")}</p>}
        <div className="amfn-ready-actions">
          <button className="amfn-link" type="button" onClick={onEdit}>Edit recordings</button>
          <button className="amfn-link" type="button" onClick={onChooseCognition}>Choose cognitive source</button>
          <MultimodalAction onClick={onStart} disabled={busy || !data.can_begin} describedBy={data.can_begin ? undefined : "amfn-readiness"}>Begin analysis</MultimodalAction>
        </div>
      </div>}
    </section>
    {completed && <ReportDeliveryNote item={job} onRetry={onRetry} busy={busy}/>}
  </>;
}

export default function Multimodal({ id, job, jobError, onCreate, onActivate, onSessionChanged, onTasks, onHistory, onStartNew, onJob, autoStartRequest, onAutoStartHandled, initialCollection, onRecordingSaved, onOpenReport, onLiveStage, autoReportEmail=true }) {
  const initial = initialCollection?.session_id===id ? initialCollection : null;
  const cached = id ? cachedMultimodal(id) : null;
  const [data,setData] = useState(initial||cached);
  const [loading,setLoading] = useState(Boolean(id) && !initial && !cached);
  const [refreshing,setRefreshing]=useState(Boolean(id)&&!initial);
  const [loadFailure,setLoadFailure] = useState(null);
  const [retry,setRetry] = useState(0);
  const [stage,setStage] = useState(null);
  const [busy,setBusy] = useState(false);
  const [checking,setChecking] = useState(false);
  const [progress,setProgress] = useState({percent:0,phase:"starting"});
  const [accepted,setAccepted] = useState(false);
  const [historyLoading,setHistoryLoading]=useState(false);
  const live=useRef(true);
  const ownerToken=useRef(localStorage.getItem("attendx-auth-token"));
  useEffect(()=>{live.current=true;return()=>{live.current=false;};},[]);
  const [error,setError] = useState("");
  const pending = useRef(false);
  // ATTENDX_REVIEWER_DEMO_V1
  const handledAutoRequest = useRef(null);
  const [startRequested, setStartRequested] = useState(null);
  const [cognitiveIntake, setCognitiveIntake] = useState(null);
  const [intakeWorking, setIntakeWorking] = useState(false);
  const intakeLock = useRef(null);
  const starting = useRef(null);
  const transfer = useRef(null);
  
  const heading = useRef(null);
  const focusNext = useRef(false);
  const draftId = useRef(id);

  useEffect(() => {
    const controller = new AbortController();
    draftId.current = id;
    if (id && initial && retry===0) {
      setData(initial);setLoading(false);setRefreshing(false);setStage("eeg");
    } else if (id && retry===0 && !autoStartRequest && freshMultimodal(id)) {
      setData(freshMultimodal(id));setStage(null);setLoading(false);setRefreshing(false);
    } else if (id) {
      setLoading(!cached || retry>0); setRefreshing(true); setLoadFailure(null); setError("");
      getMultimodal(id,controller.signal).then(value=>{
        if(controller.signal.aborted)return;
        setData(value); setStage(null); setLoading(false);setRefreshing(false);
      }).catch(reason=>{
        if (controller.signal.aborted) return;
        const missing = reason.status === 404 && reason.message === "This multimodal analysis was not found.";
        const message = missing ? "This analysis may have been removed or belong to another account."
          : reason.name === "TimeoutError" ? "The analysis service took too long to respond."
          : reason.status === 404 ? "The analysis service is unavailable on this connection."
          : reason.message || "The analysis service could not be reached.";
        setLoadFailure({ missing, message });
        setLoading(false);setRefreshing(false);
      });
    } else {
      setData(null); setStage(null); setLoading(false);setRefreshing(false); setLoadFailure(null); setError("");
    }
    return () => {
      controller.abort();
      transfer.current?.abort();
      if (intakeLock.current) {
        intakeLock.current.cancelled = true;
        intakeLock.current.controller.abort();
      }
      starting.current?.abort();
    };
  },[id,retry]);

  const current = stage || collectionStage(data);
  const visual = data && !stage ? analysisVisual(job || data.job,current==="ready") : null;
  useEffect(()=>{
    const activeJob=job||data?.job;
    const value=activeJob?.status==="completed"&&activeJob.report_id?"report_ready":activeJob?.status==="running"?"processing":activeJob?.status==="queued"?"queued":checking&&["eeg","mri"].includes(current)?(progress.phase==="transferring"||progress.phase==="starting"?"uploading_":"checking_")+current:loading?null:current;
    onLiveStage?.(id||null,value);
  },[id,current,checking,progress.phase,job?.status,job?.report_id,data?.job?.status,loading,onLiveStage]);

  useLayoutEffect(() => {
    if (loading || !focusNext.current || !heading.current) return;
    const title = heading.current;
    title.focus();
    if (title.getBoundingClientRect().top < 75) title.scrollIntoView({block:"start"});
    focusNext.current=false;
  },[current,loading,visual]);

  function cancelCognitiveIntake() {
    const op = intakeLock.current;
    if (op) {
      op.cancelled = true;
      // An uploaded request may commit even if the browser aborts it. Keep
      // the mutation lock until it terminates; a cancelled response never starts analysis.
      if (op.phase === "selected" || op.phase === "reading") op.controller.abort();
    }
    setCognitiveIntake(null);
    setStartRequested(null);
  }

  function go(next) {
    cancelCognitiveIntake();
    if (next && autoStartRequest && handledAutoRequest.current !== autoStartRequest) {
      handledAutoRequest.current = autoStartRequest;
      onAutoStartHandled?.();
    }
    focusNext.current=true; setStage(next); setError("");
  }

  async function perform(action) {
    if (pending.current || refreshing || historyLoading) return;
    pending.current=true; setBusy(true); setError("");
    try { await action(); }
    catch (reason) { if (reason.name!=="AbortError") setError(reason.message || "The request could not be completed. Try again."); }
    finally { pending.current=false; setBusy(false); }
  }

  function startAnalysis(expectedSource = null) {
    return perform(async()=>{
      if (!data?.can_begin || data.session_id!==id || !live.current ||
          ownerToken.current !== localStorage.getItem("attendx-auth-token")) {
        throw new Error("The analysis is not ready to start.");
      }
      if (expectedSource && !cognitiveAccepted(data, id, expectedSource)) {
        throw new Error("The selected assessment changed. Choose the cognitive source again.");
      }
      focusNext.current=true;
      const controller = new AbortController();
      starting.current = controller;
      const timer = setTimeout(() => controller.abort(new DOMException("Submitting took too long. Check the current analysis before retrying.","TimeoutError")),60_000);
      try {
        const result = await beginMultimodal(id, {expectedSource, signal:controller.signal});
        if (live.current && !controller.signal.aborted && ownerToken.current === localStorage.getItem("attendx-auth-token")) {
          onJob(result);
        }
      } finally {
        clearTimeout(timer);
        if (starting.current === controller) starting.current = null;
      }
    });
  }

  useEffect(()=>{
    const taskRequest = autoStartRequest && handledAutoRequest.current!==autoStartRequest;
    const explicitSource = typeof startRequested === "string" ? startRequested : null;
    const decision = autoAnalysisDecision({requested:taskRequest || explicitSource, loading:loading||refreshing||historyLoading, stage, data, id, job, busy:busy || pending.current || intakeWorking});
    if (decision==="wait") return;
    if (taskRequest) {
      handledAutoRequest.current=autoStartRequest;
      onAutoStartHandled?.();
    }
    if (explicitSource) setStartRequested(null);
    if (decision==="submit") {
      void startAnalysis(explicitSource || cognitiveAccepted(data,id));
    }
  },[autoStartRequest,startRequested,loading,refreshing,historyLoading,stage,data,id,job,busy,intakeWorking]);

  function save(body) {
    return perform(async()=>{
      const sessionId = draftId.current || (await onCreate()).session_id;
      draftId.current = sessionId;
      const next=await saveMultimodalDetails(sessionId,body);
      setData(next);
      onSessionChanged(sessionId);
      go("eeg");
      if (!id) onActivate(sessionId,next);
    });
  }

  function upload(file) {
    return perform(async()=>{
      const primary=file.filter(part=>data.formats[current].some(suffix=>part.name.toLowerCase().endsWith(suffix)));
      if(primary.length!==1) throw new Error("Choose one recording together with its matching sidecars.");
      setProgress({percent:0,phase:"starting"});
      transfer.current=uploadResearchFileWithProgress(current,primary[0],id,(percent,phase)=>setProgress({percent,phase:phase||(percent===100?"checking":"transferring")}),{companions:file.filter(part=>part!==primary[0])});
      setChecking(true);
      const result=await transfer.current.promise.finally(()=>{
        setChecking(false);
        transfer.current=null;
      });
      if (result.validation_status!=="passed") throw new Error(result.validation_details?.reason || "This recording did not pass the file check. Choose a compatible file.");
      if(!live.current)return;
      onRecordingSaved?.(result);
      // Confirmed uploads advance immediately. Refresh compatibility before selecting a saved task.
      const next={...data,assets:[...data.assets.filter(asset=>asset.modality!==current),result],can_begin:false,history:[],cognition_compatible:false};
      setData(rememberMultimodal(next,ownerToken.current,false));
      go(current==="eeg" ? "mri" : "cognition");
      if(current==="mri") {
        setHistoryLoading(true);
        void getMultimodal(id).then(value=>{if(live.current)setData(value);}).catch(()=>{if(live.current)setError("Measurements saved. Could not refresh compatible history; reopen the analysis to retry.");}).finally(()=>{if(live.current)setHistoryLoading(false);});
      }
      // mergeRecording already updates the account-scoped workspace. The collection refresh after MRI is sufficient here.
    });
  }

  function confirmLegacy(){
    return window.confirm(`Confirm that you personally completed this earlier assessment at age ${data.details.age}, that these EEG and MRI recordings belong to you, and that reuse is authorized. If not, cancel and choose a matching assessment.`);
  }
  async function cognitiveOperation(file, record = null) {
    if (!id || pending.current || refreshing || historyLoading || intakeLock.current) return;
    if (!file && !record) return;
    const op = {controller:new AbortController(), phase:file ? "selected" : "selecting", cancelled:false};
    const {signal} = op.controller;
    const isCurrent = () => live.current && intakeLock.current === op && !op.cancelled &&
      !signal.aborted && ownerToken.current === localStorage.getItem("attendx-auth-token");
    const state = (phase, reason = "") => {
      op.phase = phase;
      if (isCurrent()) setCognitiveIntake({phase,file,error:reason});
    };
    intakeLock.current = op;
    setIntakeWorking(true); setError(""); setStartRequested(null);
    state(op.phase);
    let timer;
    try {
      let next, expected;
      const useHistory = async (source, needsConfirmation) => {
        if (needsConfirmation && !confirmLegacy()) {
          state("rejected", "Confirmation was cancelled. Choose a matching assessment or another PDF.");
          return null;
        }
        if (!isCurrent()) return null;
        state("selecting");
        timer = setTimeout(() => op.controller.abort(new DOMException("Selection timed out","TimeoutError")), 60_000);
        return selectCognitiveHistory(id, source, {signal});
      };
      if (file) {
        const result = await verifyCognitivePdf(id, file, {signal, onPhase:state});
        if (!isCurrent()) return;
        if (result.confirmation_source) {
          next = await useHistory(result.confirmation_source, true);
          if (!next) return;
        } else {
          if (!result.compatible) throw new Error(result.reason || "The PDF is not compatible with these recordings.");
          next = result.collection;
          expected = result.source_id || null;
        }
      } else {
        next = await useHistory(record.source_id, record.requires_confirmation || record.compatibility==="confirmation_required");
        if (!next) return;
        if (!record.requires_confirmation && record.compatibility !== "confirmation_required") expected = record.source_id;
      }
      if (!isCurrent()) return;
      const selected = cognitiveAccepted(next,id,expected);
      if (!selected) throw new Error("The selected cognitive source could not be confirmed. Choose it again.");
      setData(rememberMultimodal(next,ownerToken.current));
      state("accepted");
      focusNext.current = true;
      setStage(null);
      setStartRequested(selected);
    } catch (reason) {
      if (op.controller.signal.reason?.name === "TimeoutError" && live.current && intakeLock.current === op && !op.cancelled
          && ownerToken.current === localStorage.getItem("attendx-auth-token")) {
        setCognitiveIntake({phase:"rejected",file,error:intakeError(op.controller.signal.reason)});
      } else if (isCurrent() && reason.name !== "AbortError") state("rejected",intakeError(reason));
    } finally {
      if (timer) clearTimeout(timer);
      if (intakeLock.current === op) {
        intakeLock.current = null;
        if (live.current) setIntakeWorking(false);
      }
    }
  }

  return <div className="amfn-page">
    <header className="amfn-intro">
      <p className="amfn-kicker">Combined measurements</p>
      <h1>Multimodal analysis</h1>
      <p>Three complementary perspectives. One integrated analysis.</p>
    </header>
    {cognitiveIntake?.phase === "accepted" && <p className="amfn-cognitive-acceptance" role="status">
      <Check size={16} aria-hidden="true"/> Cognitive measurements accepted.
      {cognitiveIntake.file && <span> {cognitiveIntake.file.name}</span>}
      {visual === "ready" && busy && " Preparing your analysis…"}
    </p>}
    {refreshing&&!loading&&<p className="amfn-helper" role="status">Synchronizing saved measurements…</p>}
    {loading ? <p className="amfn-loading" role="status">Opening your analysis…</p> :
      loadFailure ? <section className="amfn-card"><h2>Analysis unavailable.</h2>
        <p role="alert" className="amfn-error">{loadFailure.message}</p>
        {loadFailure.missing ? <MultimodalAction onClick={onStartNew}>Start a new analysis</MultimodalAction>
          : <MultimodalAction onClick={()=>{focusNext.current=true;setRetry(value=>value+1);}}>Retry</MultimodalAction>}
      </section> :
      data?.legacy || data?.status==="cancelled" && !data.job ? <section className="amfn-card">
        <h2>{data.legacy ? "Start a new collection." : "This analysis was abandoned."}</h2>
        <p className="amfn-description">{data.legacy ? "This analysis predates the new intake and cannot verify which individual the existing measurements belong to. Saved reports are available in Analysis history." : "Start a new analysis to add measurements."}</p>
        <MultimodalAction onClick={onStartNew} disabled={busy}>New analysis</MultimodalAction>
      </section> : visual==="ready" ? <section className="amfn-card">
        <h2 ref={heading} tabIndex={-1}>{!data.can_begin ? "Measurements saved." : busy || (autoStartRequest && handledAutoRequest.current!==autoStartRequest) || startRequested ? "Submitting your analysis…" : "Analysis ready."}</h2>
        {!data.can_begin ? <>
          <p className="amfn-description">Your inputs are saved. Analysis has not started because the following requirements remain:</p>
          <ul id="amfn-readiness" className="amfn-blockers">{data.blockers.map((blocker,index)=><li key={index}>{blocker}</li>)}</ul>
          <div className="amfn-ready-actions">
            <button type="button" className="amfn-link" onClick={()=>go("cognition")} disabled={busy||refreshing}>Choose cognitive source</button>
            <button type="button" className="amfn-link" onClick={()=>go("eeg")} disabled={busy||refreshing}>Edit recordings</button>
            <MultimodalAction disabled={busy} onClick={()=>{setLoading(true);setRetry(value=>value+1);}}>Check again</MultimodalAction>
          </div>
        </> : <>
          <p role="status" className="amfn-description">{busy ? "Submitting the saved measurements to the analysis service." : "Your saved inputs are ready for the analysis service."}</p>
          {!busy && !startRequested && !(autoStartRequest && handledAutoRequest.current!==autoStartRequest) && <div className="amfn-ready-actions">
            <button type="button" className="amfn-link" onClick={()=>go("cognition")} disabled={refreshing||historyLoading}>Choose cognitive source</button>
            <MultimodalAction disabled={refreshing||historyLoading} onClick={()=>startAnalysis(cognitiveAccepted(data,id))}>{error ? "Retry analysis" : "Resume analysis"}</MultimodalAction>
          </div>}
        </>}
        {error && <p className="amfn-error" role="alert">{error}</p>}
      </section> : visual ? <>
        <Convergence visual={visual} data={data} job={job || data.job} heading={heading} busy={busy||refreshing} jobError={jobError}
          onEdit={()=>go("eeg")} onChooseCognition={()=>go("cognition")} onStart={()=>startAnalysis()}
          onHistory={onHistory} onStartNew={onStartNew} onOpenReport={onOpenReport} onRetry={()=>perform(async()=>{await retryMultimodalEmail(id);onSessionChanged(id);})}/>
        {error && <p className="amfn-wide-error amfn-error" role="alert">{error}</p>}
      </> : <>
        <ModalityJourney stage={current} data={data}/>
        <section className="amfn-card">
          <div key={current} className="amfn-card-stage">
            {current==="details" ? <DetailsForm previous={data?.details} onSave={save} busy={busy||refreshing} heading={heading} autoReportEmail={autoReportEmail}/> :
              fileStages[current] ? <Recording stage={current} data={data} heading={heading} busy={busy||refreshing||historyLoading} checking={checking} accepted={accepted} progress={progress}
                onUpload={upload} onBack={()=>go(current==="mri" ? "eeg" : data.assets.length ? null : "details")}
                onKeep={()=>go(current==="eeg" ? "mri" : "cognition")}/> :
                <Cognitive stage={current} data={data} heading={heading} onBack={()=>go(current==="cognition" ? "mri" : "cognition")}
                  onPdf={file=>void cognitiveOperation(file)} busy={busy||refreshing} historyLoading={historyLoading} onReturn={()=>go(null)}
                  intake={cognitiveIntake} intakeWorking={intakeWorking} onCancelIntake={cancelCognitiveIntake}
                  onDownloadVerified={source=>perform(()=>downloadVerifiedCognitivePdf(id,source,{shouldDownload:()=>live.current}))}
                  onSelectHistory={source=>void cognitiveOperation(null,source)}
                  onChoose={choice=>choice==="task" ? onTasks(id) : go(`cognition_${choice}`)}/>}
          </div>
          {error && <p className="amfn-error" role="alert">{error}</p>}
          {id && !data?.job && <details className="amfn-abandon">
            <summary>Abandon analysis</summary>
            <p>Stop this collection and remove it from active analyses. Existing records will be retained.</p>
            <button type="button" className="amfn-link" disabled={busy || accepted} onClick={()=>perform(async()=>{
              await abandonMultimodal(id);
              onSessionChanged(id);
              onActivate(null);
            })}>Confirm abandonment</button>
          </details>}
        </section>
      </>}
  </div>;
}

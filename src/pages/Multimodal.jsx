import { useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import { Activity, Brain, Scan, ArrowDown, ArrowLeft, ArrowRight, ArrowUpRight, Check, ChevronRight, Mail, Upload } from "lucide-react";
import { EEGArt, MRIArt, CognitiveArt } from "../components/MultimodalArt.jsx";
import ConvergenceSculpture from "../components/ConvergenceSculpture.jsx";
import { uploadResearchFileWithProgress } from "../api.js";
import { pilotAssessmentUrl } from "../services/pilotAssessmentUrl.js";
import { usesVercelGateway } from "../services/apiUrl.js";
// ATTENDX_ORIGINAL_SOURCE_V1
import {
  verifyCognitivePdf, selectCognitiveHistory, downloadVerifiedCognitivePdf, abandonMultimodal, beginMultimodal, getMultimodal, cachedMultimodal, freshMultimodal, rememberMultimodal, retryMultimodalEmail, saveMultimodalDetails, saveReportDelivery,
} from "../services/participantRepository.js";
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
  }));
  const minor = fields.age !== "" && Number(fields.age) < 18;
  const requiresAuthorization = fields.subject === "other" || minor || fields.use === "existing";
  const valid = fields.subject && fields.age !== "" && Number(fields.age) >= 0 && Number(fields.age) <= 120
    && fields.sex_male !== "" && (minor ? fields.guardian_permission && fields.assent : fields.adult_permission)
    && (!requiresAuthorization || fields.authorized_use);

  function setField(name, value) {
    setFields(previous => ["subject","age"].includes(name)
      ? { ...previous, [name]:value, adult_permission:false, guardian_permission:false, assent:false, authorized_use:false }
      : { ...previous, [name]:value });
  }
  const permission = (name, label) => <label className="amfn-check">
    <input type="checkbox" checked={fields[name]} onChange={event => setField(name,event.target.checked)}/>
    <span>{label}</span>
  </label>;

  return <form onSubmit={event => {
    event.preventDefault();
    if (valid && !busy) onSave({ ...fields, age:Number(fields.age), sex_male:Number(fields.sex_male), auto_report_email:autoReportEmail && fields.subject==="self" && !minor });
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
        {fields.subject==="self" && !minor && autoReportEmail && <p>Your completed PDF will automatically be emailed to your verified account. You can disable this for new assessments in Account Settings.</p>}
        <details>
          <summary>Read consent and data information <ArrowDown size={13} aria-hidden="true"/></summary>
          <p>Follow the approved consent or data-use procedure that applies to your project and keep its records separately. This form records your confirmation. Participants can stop at any time. Research outputs do not establish a diagnosis.</p>
          <p>Recordings and task measurements are stored with this account. Amoeba does not receive these files or measurements. For adult self-assessments, the completed PDF is automatically emailed to your verified account if automatic email is enabled in Account Settings. You can turn delivery off before analysis. For other participants, report email requires separate authorization.</p>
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
      </div>
    </fieldset>
    <MultimodalAction type="submit" disabled={!valid || busy}>{busy ? "Saving…" : "Continue"}</MultimodalAction>
  </form>;
}

function FileDrop({ name, accepts, onFile, disabled, multiple=false }) {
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
    <button type="button" className="amfn-browse" disabled={disabled} aria-label={`Browse ${name} files`} onClick={()=>input.current.click()}>Browse files</button>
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
function Cognitive({ stage, data, heading, onChoose, onBack, onPdf, onSelectHistory, onDownloadVerified, onReturn, busy, historyLoading }) {
  if (stage === "cognition_import" || stage === "cognition_history") {
    const importing = stage === "cognition_import";
    return <>
      <div className="amfn-art amfn-art-small"><CognitiveArt kind={importing ? "import" : "history"}/></div>
      <p className="amfn-kicker">Cognition · Attention &amp; performance</p>
      <h2 ref={heading} tabIndex={-1}>{importing ? "Import a report." : "Use analysis history."}</h2>
      <p className="amfn-description">{importing ? "Choose an authorized cognitive PDF for these recordings." : historyLoading ? "Checking saved assessments…" : data.history.length ? "Choose an eligible assessment for these recordings." : data.history_reason}</p>
      {data.focus_unfinished && <p className="amfn-helper">Your unfinished cognitive assessment stays saved in AttenDx Focus. These input options use separate measurements.</p>}
      {importing && <>
        <FileDrop name="PDF" accepts={[".pdf"]} onFile={onPdf} disabled={busy}/>
      </>}
      {!importing && data.history.length > 0 && <div className="amfn-cognitive-choices">
        {data.history.map(record=><div key={record.source_id}>
        <button type="button" key={record.source_id} disabled={busy} onClick={()=>onSelectHistory(record.source_id,record.requires_confirmation)}>
          <CognitiveArt kind="history"/><span><strong>{record.source_kind==="browser" ? "Browser cognitive assessment" : "Research cognitive assessment"}</strong>
            <small>{record.requires_confirmation ? "Confirm original age and participant · " : ""}{[record.assessment_id, record.assessment_date && new Date(record.assessment_date).toLocaleDateString()].filter(Boolean).join(" · ")}</small></span>
          <ChevronRight size={16} aria-hidden="true"/>
        </button>
        {record.pdf_available && <button type="button" className="amfn-link" disabled={busy} onClick={()=>onDownloadVerified(record.source_id)}>Download PDF</button>}
        </div>)}
      </div>}
      <Back onClick={onBack}/>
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
    {data.email_delivery!=="disabled" && <p className="amfn-helper">Your report will be emailed when ready.</p>}
    <div className="amfn-actions"><Back onClick={onBack} disabled={busy}/>
      {(data.cognition_recorded || data.cognition_compatible) && <button className="amfn-link" type="button" onClick={onReturn}>View analysis status <ArrowRight size={14} aria-hidden="true"/></button>}
    </div>
  </>;
}

function DeliveryNote({ job, onRetry, busy }) {
  if (!job || !["secure_link", "pdf_attachment"].includes(job.email_delivery)) return null;
  const copy = {
    pending:"Sending your report to your email…",
    sending:"Sending your report to your email…",
    sent:job.email_delivery === "pdf_attachment" ? "Report PDF sent to your email." : "Report access link sent to your email.",
    failed:"Unable to send report email.",
  }[job.email_status];
  return copy && <p className="amfn-delivery-note" role="status"><Mail size={15} aria-hidden="true"/>{copy}
    {job.email_status==="failed" && <button className="amfn-link" type="button" disabled={busy} onClick={onRetry}>Retry</button>}
  </p>;
}

function Convergence({ visual, data, job, heading, onEdit, onChooseCognition, onStart, onHistory, onStartNew, onRetry, busy, jobError, onOpenReport }) {
  const completed = visual === "complete";
  const editing = ["failed", "cancelled"].includes(visual);
  const mesh = ["queued","running","failed","cancelled"].includes(visual) ? "ready" : visual;
  const [kicker,title,copy] = jobCopy[visual === "preparing" || visual === "running" ? job?.phase : visual] || jobCopy[visual] || [
    "", "Everything comes together.", data.cognition_compatible ? "Your measurements are saved."
      : "Your recordings and descriptive cognitive measurements are saved.",
  ];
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
        {data.email_delivery!=="disabled" && <p className="amfn-helper">Your report will be emailed when ready.</p>}
      </div>}
    </section>
    {completed && <DeliveryNote job={job} onRetry={onRetry} busy={busy}/>}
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
  const resumedDemo = useRef(null);
  const [startRequested, setStartRequested] = useState(false);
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
    return () => { controller.abort(); transfer.current?.abort(); };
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

  function go(next) {
    focusNext.current=true; setStage(next); setError("");
  }

  async function perform(action) {
    if (pending.current || refreshing || historyLoading) return;
    pending.current=true; setBusy(true); setError("");
    try { await action(); }
    catch (reason) { if (reason.name!=="AbortError") setError(reason.message || "The request could not be completed. Try again."); }
    finally { pending.current=false; setBusy(false); }
  }

  async function importOriginal(file) {
    if (!file) return;
    return perform(async()=>{
      if(file.size>32768) throw new Error("Choose a participant-only source JSON, not a full cohort export.");
      const body=JSON.parse(await file.text());
      if(!window.confirm("Confirm these are original HBN measurements for the same participant and visit, and this cloud processing is authorized.")) return;
      body.confirmed=true;
      const response=await fetch(pilotAssessmentUrl(`/api/multimodal/${encodeURIComponent(id)}/original-source`),{method:"POST",headers:{"Content-Type":"application/json",Authorization:`Bearer ${localStorage.getItem("attendx-auth-token")}`},body:JSON.stringify(body)});
      const result=await response.json();
      if(!response.ok) throw new Error(typeof result.detail==="string" ? result.detail : "Original source import failed.");
      setData(result);go(null);setStartRequested(true);
    });
  }
  function startAnalysis() {
    return perform(async()=>{
      if (!data?.can_begin || data.session_id!==id) throw new Error("The analysis is not ready to start.");
      focusNext.current=true;
      if(data.details?.subject==="self"&&data.details.age>=18&&data.email_available){
        const desired=autoReportEmail?(data.email_attachment_available?"pdf_attachment":"secure_link"):"disabled";
        if(data.email_delivery!==desired)await saveReportDelivery(id,desired);
      }
      onJob(await beginMultimodal(id));
    });
  }

  useEffect(()=>{
    const taskRequest = autoStartRequest && handledAutoRequest.current!==autoStartRequest;
    const resumeSaved = usesVercelGateway && Boolean(data?.can_begin && data?.cognition_recorded && resumedDemo.current!==id);
    const decision = autoAnalysisDecision({requested:taskRequest || startRequested || resumeSaved, loading:loading||refreshing||historyLoading, stage, data, id, job, busy:busy || pending.current});
    if (decision==="wait") return;
    if (taskRequest) {
      handledAutoRequest.current=autoStartRequest;
      onAutoStartHandled?.();
    }
    if (startRequested) setStartRequested(false);
    if (decision==="submit") {
      resumedDemo.current=id;
      void startAnalysis();
    }
  },[autoStartRequest,startRequested,loading,refreshing,historyLoading,stage,data,id,job,busy]);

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
  function checkPdf(file) {
    return perform(async()=>{
      if (!file.name.toLowerCase().endsWith(".pdf") || await file.slice(0,5).text() !== "%PDF-") {
        throw new Error("Choose a valid AttenDx PDF.");
      }
      const result = await verifyCognitivePdf(id,file);
      if(result.confirmation_source){
        if(!confirmLegacy())return;
        setData(rememberMultimodal(await selectCognitiveHistory(id,result.confirmation_source),ownerToken.current));
      } else {
        if (!result.compatible) throw new Error(result.reason);
        setData(rememberMultimodal(result.collection,ownerToken.current));
      }
      go(null);
      setStartRequested(true);
    });
  }

  return <div className="amfn-page">
    <header className="amfn-intro">
      <p className="amfn-kicker">Combined measurements</p>
      <h1>Multimodal analysis</h1>
      <p>Three complementary perspectives. One integrated analysis.</p>
    </header>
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
            {usesVercelGateway && <label className="amfn-link">Import original HBN source JSON <input type="file" accept=".json,application/json" disabled={busy} onChange={event=>{const file=event.target.files?.[0];event.target.value="";void importOriginal(file);}}/></label>}
            <button type="button" className="amfn-link" onClick={()=>go("eeg")} disabled={busy||refreshing}>Edit recordings</button>
            <MultimodalAction disabled={busy} onClick={()=>{setLoading(true);setStartRequested(true);setRetry(value=>value+1);}}>Check again</MultimodalAction>
          </div>
        </> : <>
          <p role="status" className="amfn-description">{busy ? "Submitting the saved measurements to the analysis service." : "Your saved inputs are ready for the analysis service."}</p>
          {!busy && !startRequested && !(autoStartRequest && handledAutoRequest.current!==autoStartRequest) && <MultimodalAction disabled={refreshing||historyLoading} onClick={startAnalysis}>{error ? "Retry analysis" : "Resume analysis"}</MultimodalAction>}
        </>}
        {error && <p className="amfn-error" role="alert">{error}</p>}
      </section> : visual ? <>
        <Convergence visual={visual} data={data} job={job || data.job} heading={heading} busy={busy||refreshing} jobError={jobError}
          onEdit={()=>go("eeg")} onChooseCognition={()=>go("cognition")} onStart={startAnalysis}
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
                  onPdf={checkPdf} busy={busy||refreshing} historyLoading={historyLoading} onReturn={()=>go(null)}
                          onDownloadVerified={source=>perform(()=>downloadVerifiedCognitivePdf(id,source))}
                  onSelectHistory={(source,requiresConfirmation)=>perform(async()=>{if(requiresConfirmation&&!confirmLegacy())return;setData(rememberMultimodal(await selectCognitiveHistory(id,source),ownerToken.current));go(null);setStartRequested(true);})} onChoose={choice=>choice==="task" ? onTasks(id) : go(`cognition_${choice}`)}/>}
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

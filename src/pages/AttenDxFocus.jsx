import { useEffect, useRef, useState } from "react";
import { ArrowRight, Brain, Check, Download, Pause, RotateCcw } from "lucide-react";
import { RESEARCH_FOCUS_VERSION, researchSaatWindow, completedFocusTasks, TASKS, focusPlans, focusEvent, summarizeFocus } from "../features/focusProtocol.js";
import { claimFocusCheckpoint, discardFocusCheckpoint, downloadCognitiveReport, getCognitivePdf, getAssessmentSession, listFocusCheckpoints, saveFocusAttempt, startFocusCheckpoint, updateFocusCheckpoint } from "../services/participantRepository.js";
import "./attendx-focus.css";

const lessons = [
  ["Attention & response control","Respond to the target.","Respond when the symbol appears in the upper half. Do nothing when it appears in the lower half.","Press Space or select Respond."],
  ["Selective attention","Find the center.","Choose the direction of the middle arrow. Ignore the arrows surrounding it.","Use the arrow keys or the on-screen controls."],
  ["Cognitive flexibility","Follow the rule.","Match the displayed card by its color or shape. Pay attention when the rule changes.","Use the arrow keys or select a matching card."],
];

function StimulusArt({ task=null, report=false }) {
  return <svg viewBox="0 0 360 210" aria-hidden="true">
    {[86,116,150].map(r=><ellipse key={r} cx="180" cy="105" rx={r} ry={r*.57} fill="none" stroke="#c9a78c" opacity=".42" transform="rotate(-13 180 105)"/>)}
    {report ? <g transform="translate(135 35)">
      <path d="M0 0h62l29 30v108H0z" fill="#fffdf9" stroke="#c9a78c"/><path d="M62 0v30h29M18 47h54m-54 14h44" fill="none" stroke="#c9a78c"/>
      <path d="m26 99 13 13 26-30" fill="none" stroke="#a35430" strokeWidth="5" strokeLinecap="round"/>
    </g> : <>
      {(task===null || task===0) && <g transform={task===null?"translate(41 44) rotate(-12 50 65)":"translate(130 36)"}>
        <rect width="100" height="132" rx="12" fill="#fffdf9" stroke="#c9a78c"/><rect x="12" y="14" width="76" height="104" rx="6" fill="#f3e6da"/>
        <path d="M12 66h76" stroke="#c9a78c"/><circle cx="50" cy="40" r="9" fill="#a35430"/><circle cx="50" cy="91" r="9" fill="none" stroke="#aa8065"/>
      </g>}
      {(task===null || task===2) && <g transform={task===null?"translate(220 44) rotate(12 50 65)":"translate(130 36)"}>
        <rect width="100" height="132" rx="12" fill="#fffdf9" stroke="#c9a78c"/><rect x="12" y="14" width="76" height="104" rx="6" fill="#f3e6da"/>
        <path d="m50 27 11 20H39z" fill="#a35430"/><circle cx="33" cy="86" r="10" fill="#a35430"/><path d="m68 75 11 20H57z" fill="#b5896d"/>
        <path d="M23 61h54" stroke="#c9a78c"/>
      </g>}
      {(task===null || task===1) && <g transform="translate(120 22)">
        <rect x="3" y="5" width="120" height="155" rx="14" fill="#aa8065" opacity=".15"/>
        <rect width="120" height="155" rx="14" fill="#fffdf9" stroke="#c9a78c"/><rect x="9" y="47" width="102" height="61" rx="8" fill="#f3e6da"/>
        <text x="60" y="84" textAnchor="middle" fontSize="19" fill="#936148">← ← <tspan fill="#a35430" fontWeight="bold">→</tspan> ← ←</text>
        <path d="M32 127h56" stroke="#c9a78c"/>
      </g>}
    </>}
  </svg>;
}

function Dialog({ children, className="", label, onDismiss }) {
  const ref=useRef(null);
  useEffect(()=>{
    const dialog=ref.current;
    dialog.showModal();
    return ()=>dialog.close();
  },[]);
  return <dialog ref={ref} className={`focus-dialog ${className}`} aria-label={label}
    onCancel={event=>{event.preventDefault();onDismiss?.();}}>{children}</dialog>;
}

const nice=(value,unit)=>Number.isFinite(value)?`${Math.round(value)}${unit}`:"Unavailable";
const ratio=value=>Number.isFinite(value)?nice(value*100,"%"):"Unavailable";

// ATTENDX_AUTO_ANALYSIS_V1
function Results({ data, assessmentId, pdf, linked, saving, error, onRetry, onDownload, onDone, onDiscard, saved = false }) {
  const totals=data.saat?.totals;
  const metrics=[
    ["SAAT target hit rate", ratio(totals?.hitRate)], ["Median SAAT hit time",Number.isFinite(totals?.medianReactionTimeMs)?nice(totals.medianReactionTimeMs," ms"):"Not measured"],
    ["Flanker accuracy",ratio(data.flanker?.attendx_flanker_accuracy_overall)],
    ["Card Sort accuracy",ratio(data.card_sort?.attendx_dccs_accuracy_overall)],
  ];
  const content=<>
    <StimulusArt report/>
    <p className="focus-kicker">Assessment complete</p><h2>Your performance.</h2>
    {assessmentId && <p className="focus-detail">Assessment {assessmentId}</p>}
    <dl>{metrics.map(([label,value])=><div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>
    {totals && <p className="focus-detail">{totals.omissions} missed targets · {totals.falseAlarms} false alarms</p>}
    {saving && <p role="status">{saved?"Preparing your PDF…":"Saving your assessment…"}</p>}
    {error && <p role="alert">{error} <button className="focus-link" onClick={onRetry}>Retry</button></p>}
    <div className="focus-actions">
      <button className={linked?"focus-secondary":"focus-primary"} disabled={saving || Boolean(onDiscard) || (!assessmentId)} onClick={onDownload}><Download size={16}/> Download PDF</button>
      <button className={linked?"focus-primary":"focus-secondary"} disabled={saving || Boolean(onDiscard)} onClick={()=>onDone(true)}>{linked?"Continue to analysis":saved?"Analysis History":"Done"}{linked && <ArrowRight size={16}/>}</button>
    </div>
    {onDiscard && <button className="focus-link focus-detail" onClick={onDiscard}>Continue later</button>}
  </>;
  if (saved) return <section className="focus-results focus-saved-results" aria-label="Saved cognitive assessment results">{content}</section>;
  return <Dialog label="Assessment results" className="focus-results" onDismiss={()=>onDone(false)}>{content}</Dialog>;
}

export function SavedCognitiveReport({ sessionId, attemptId, onBack, onSessionExpired }) {
  const [session, setSession] = useState(null);
  const [error, setError] = useState("");
  const [downloadError, setDownloadError] = useState("");
  const [downloading, setDownloading] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const expired = useRef(onSessionExpired);
  expired.current = onSessionExpired;
  useEffect(() => {
    let active = true;
    setError("");
    setSession(null);
    getAssessmentSession(sessionId, attemptId).then(data => {
      if (!active) return;
      if (data.analysis_type !== "cognitive" || !data.behavioral?.report_available) {
        setError("This cognitive report is not available for this account.");
        return;
      }
      setSession(data);
    }).catch(reason => {
      if (!active) return;
      if (reason.status === 401) return expired.current?.();
      setError(reason.status === 403 || reason.status === 404 ? "This cognitive report is not available for this account." : "Could not open the report. Try again.");
    });
    return () => { active = false; };
  }, [sessionId, attemptId, attempt]);
  async function download() {
    if (downloading) return;
    setDownloading(true); setDownloadError("");
    try { await downloadCognitiveReport(sessionId, undefined, attemptId); }
    catch (reason) { if (reason.status === 401) expired.current?.(); else setDownloadError(reason.message); }
    finally { setDownloading(false); }
  }
  if (!session) return <section className="ad-work-entry"><h2>Saved cognitive report</h2>
    {error ? <p role="alert">{error}</p> : <p role="status">Opening your report…</p>}
    {error && <button type="button" className="secondary-button" onClick={() => setAttempt(n=>n+1)}>Retry</button>}
    <button type="button" className="text-button" onClick={onBack}>Analysis History</button>
  </section>;
  const {saat, focus, rule_shift} = session.behavioral;
  return <Results data={{saat, flanker:focus, card_sort:rule_shift}} assessmentId={sessionId}
    saved saving={downloading} error={downloadError} onRetry={download} onDownload={download} onDone={onBack}/>;
}

function FocusBrand({ className="" }) {
  return <span className={`focus-brand ${className}`}>
    <img src="/assets/attendx-logo-symbol.png" alt="" width="30" height="30"/>
    <span>AttenDx Focus</span>
  </span>;
}

function TaskProgress({ completed, active=completed }) {
  return <ol className="focus-task-progress" aria-label="Assessment progress">{TASKS.map((item,i)=>
    <li key={item.key} data-state={i<completed?"completed":i===active?"current":"upcoming"} aria-current={i===active?"step":undefined}>
      {i<completed ? <Check size={13} aria-hidden="true"/> : i===active && <RotateCcw size={12} aria-hidden="true"/>}{item.label}
    </li>)}</ol>;
}

function InProgress({ entries, onContinue, onDiscard }) {
  if(!entries.length) return null;
  return <section className="focus-in-progress">
    <h2>In progress</h2>
    {entries.map(entry=>{
      const name=TASKS[entry.completed_tasks]?.label;
      return <article className="focus-draft" key={entry.attempt_id}>
        <Brain size={20} aria-hidden="true"/>
        <div>
          <h3>{entry.mode==="multimodal"?"Linked cognitive assessment":"Cognitive assessment"}</h3>
          <p className="focus-detail">{entry.assessment_id} · <time dateTime={entry.updated_at}>{new Date(entry.updated_at).toLocaleString([],{
            month:"short",day:"numeric",hour:"numeric",minute:"2-digit",
          })}</time></p>
          <TaskProgress completed={entry.completed_tasks}/>
          <p className="focus-detail">{entry.completed_tasks} of 3 tasks completed · {name?`${name} ready to restart`:"Ready to finish"}</p>
        </div>
        <div className="focus-draft-actions">
          <button className="focus-secondary" onClick={()=>onContinue(entry)}>Continue assessment</button>
          <button className="focus-link" onClick={()=>onDiscard(entry)}>Discard</button>
        </div>
      </article>;
    })}
  </section>;
}

// The server also fences authenticated writes by revision. Web Locks prevent
// two same-origin tabs from running the same attempt simultaneously.
function acquireAttempt(attemptId) {
  if(!navigator.locks?.request) return Promise.resolve(()=>{});
  return new Promise((resolve,reject)=>{
    navigator.locks.request(`attendx-focus-${attemptId}`,{ifAvailable:true},lock=>{
      if(!lock) {resolve(null);return;}
      return new Promise(release=>resolve(release));
    }).catch(reject);
  });
}

function AssessmentProgress({ startedAt, priorElapsed, completed, taskCompleted, taskTotal, total }) {
  const elapsedSeconds=()=>Math.floor((priorElapsed+performance.now()-startedAt)/1000);
  const [seconds,setSeconds]=useState(elapsedSeconds);
  useEffect(()=>{
    const update=()=>setSeconds(elapsedSeconds());
    const timer=window.setInterval(update,250);
    return ()=>window.clearInterval(timer);
  },[startedAt,priorElapsed]);

  const elapsed=`${String(Math.floor(seconds/60)).padStart(2,"0")}:${String(seconds%60).padStart(2,"0")}`;
  return <dl className="focus-progress" aria-label="Trial progress">
    <div><dt>Elapsed</dt><dd><time role="timer" dateTime={`PT${seconds}S`}>{elapsed}</time></dd></div>
    <div><dt>This task</dt><dd>{taskCompleted} / {taskTotal}<span className="focus-progress-unit"> trials</span></dd></div>
    <div><dt>Overall</dt><dd>{completed} / {total}<span className="focus-progress-unit"> trials</span></dd></div>
  </dl>;
}

export default function AttenDxFocus({ parent, linked=false, onCreate, onActivityChange, onSaved, onDone, onResumeLinked, autoReportEmail=true }) {
  const [phase,setPhase]=useState(parent?.behavioral?.report_available && !linked?"results":"landing");
  const [taskIndex,setTask]=useState(0);
  const [trialIndex,setTrial]=useState(0);
  const [completed,setCompleted]=useState(0);
  const [visible,setVisible]=useState(false);
  const [saving,setSaving]=useState(false);
  const [error,setError]=useState("");
  const [record,setRecord]=useState(null);
  const [pdf,setPdf]=useState(null);
  const [drafts,setDrafts]=useState([]);
  const [recovery,setRecovery]=useState(null);
  const [discard,setDiscard]=useState(null);
  const [pauseReason,setPauseReason]=useState("manual");
  const [dialogError,setDialogError]=useState("");
  const [draftError,setDraftError]=useState("");
  const [cognitiveAge,setCognitiveAge]=useState("");
  const [guardian,setGuardian]=useState(false);
  const [assent,setAssent]=useState(false);
  const [authorized,setAuthorized]=useState(false);
  const [pdfEmailAuthorized,setPdfEmailAuthorized]=useState(false);
  const minor=cognitiveAge.trim()!=="" && Number(cognitiveAge)<18;
  const run=useRef(null);
  const pending=useRef(false);
  const input=useRef(null);
  const cancel=useRef(null);
  const activity=useRef(onActivityChange);
  const mounted=useRef(true);
  const task=TASKS[taskIndex];
  const focused=["instructions","trial","paused","exiting","checkpoint"].includes(phase);
  const activeDraft=linked && drafts.find(item=>item.assessment_id===parent?.session_id);
  const openedLinked=useRef(false);
  const trial=run.current?.plans[taskIndex][trialIndex];
  const historical=parent?.behavioral;
  const data=record?.data.task_summaries || {saat:historical?.saat,flanker:historical?.focus,card_sort:historical?.rule_shift};

  useEffect(()=>{activity.current=onActivityChange;},[onActivityChange]);
  useEffect(()=>{activity.current?.(focused);return ()=>activity.current?.(false);},[focused]);
  useEffect(()=>{
    mounted.current=true;
    return ()=>{
      mounted.current=false;
      run.current?.release?.();
    };
  },[]);

  async function refreshDrafts() {
    try {
      const entries=await listFocusCheckpoints();
      if(!mounted.current) return;
      setDrafts(entries);setDraftError("");
      if(linked && !openedLinked.current) {
        openedLinked.current=true;
        const item=entries.find(entry=>entry.assessment_id===parent.session_id);
        if(item) setRecovery(item);
      }
    } catch {
      if(mounted.current) setDraftError("Could not load unfinished assessments.");
    }
  }
  useEffect(()=>{refreshDrafts();},[]);

  async function loadPdf(id) {
    const file=await getCognitivePdf(id);
    if (mounted.current) setPdf(file);
  }

  async function finish(nextRecord) {
    if (pending.current) return;
    pending.current=true;setSaving(true);setError("");
    try {
      const id=nextRecord?.assessment_session_id || parent?.session_id;
      if (nextRecord && !run.current?.saved) {
        const saved = await saveFocusAttempt(nextRecord);
        if (saved.task_summaries && mounted.current) {
          setRecord({...nextRecord, data: {...nextRecord.data, task_summaries: saved.task_summaries}});
        }
        if (run.current) {run.current.saved=true;run.current.release?.();}
        void refreshDrafts();
        onSaved?.(id);
      }
      if (!nextRecord) await loadPdf(id);
      else if (mounted.current) setPdf(null);
    } catch {
      if(mounted.current) setError(run.current?.saved || !nextRecord
        ? "The assessment is saved. The PDF could not be prepared."
        : "The assessment could not be saved. Retry before leaving.");
    } finally {pending.current=false;if(mounted.current)setSaving(false);}
  }
  useEffect(()=>{
    if (parent?.behavioral?.report_available && !linked) finish(null);
  },[]);

  function recordFor(attempt) {
    return {session_id:attempt.id,assessment_session_id:attempt.assessmentId,participant_id:attempt.participantId,
      task_version:attempt.version,status:"completed",started_at:attempt.started,
      completed_at:new Date().toISOString(),checkpoint_revision:attempt.revision,
      data:summarizeFocus(attempt.events,attempt.version)};
  }

  function stopClock(attempt) {
    if(attempt.clock===null) return;
    attempt.elapsed+=Math.max(0,Math.round(performance.now()-attempt.clock));
    attempt.clock=null;
  }

  function persist(attempt, keepalive=false) {
    return updateFocusCheckpoint(attempt.id,{revision:attempt.revision,
      events:attempt.events.slice(0,attempt.validThrough),elapsed_ms:attempt.elapsed,
      interrupted:attempt.interrupted},keepalive);
  }

  function adopt(snapshot, release) {
    const attempt={id:snapshot.attempt_id,assessmentId:snapshot.assessment_id,participantId:snapshot.participant_id,
      revision:snapshot.revision,started:snapshot.created_at,events:snapshot.events,
      validThrough:snapshot.events.length,elapsed:snapshot.elapsed_ms,clock:null,interrupted:snapshot.interrupted,
      version:snapshot.version,plans:focusPlans(Date.now()%2147483647,snapshot.version),release,saved:false,suspended:false,epoch:0};
    run.current=attempt;
    setRecord(null);setPdf(null);setCompleted(attempt.events.length);setTrial(0);
    setTask(Math.min(snapshot.completed_tasks,2));
    if(snapshot.completed_tasks===3) {
      attempt.ended=true;
      const next=recordFor(attempt);
      setRecord(next);setPhase("results");
      // The claim/start request is finished before saving the final report.
      pending.current=false;
      return finish(next);
    }
    setPhase("instructions");
  }

  async function openAttempt(entry) {
    const release=await acquireAttempt(entry.attempt_id);
    if(!release) throw new Error("This assessment is already open in another tab.");
    try {
      const snapshot=await claimFocusCheckpoint(entry);
      if(!mounted.current) {release();return;}
      setRecovery(null);
      await adopt(snapshot,release);
    } catch(reason) {release();throw reason;}
  }

  async function start() {
    if(pending.current) return;
    if(activeDraft) {setDialogError("");setRecovery(activeDraft);return;}
    pending.current=true;setSaving(true);setError("");
    try {
      const age = cognitiveAge.trim() === "" ? null : Number(cognitiveAge);
      if (!linked && (age===null || !Number.isFinite(age) || age < 5 || age > 120)) {
        throw new Error("Enter the participant’s age at assessment (5–120).");
      }
      if (!linked && age<18 && !(guardian && assent && authorized)) throw new Error("Guardian permission, participant assent and authorized use are required.");
      const session=linked?parent:await onCreate(age,{guardian,assent,authorized,pdfEmailAuthorized:autoReportEmail && pdfEmailAuthorized});
      const checkpoint=await startFocusCheckpoint(session.session_id,RESEARCH_FOCUS_VERSION);
      if(!mounted.current) return;
      if(checkpoint.created && checkpoint.claimed){
        const release=await acquireAttempt(checkpoint.attempt_id);
        if(!release)throw new Error("This assessment is already open in another tab.");
        if(!mounted.current){release();return;}
        await adopt(checkpoint,release);
      } else if(checkpoint.created) await openAttempt(checkpoint);
      else setRecovery(checkpoint);
    } catch (reason) {if(mounted.current)setError(reason.message);}
    finally {pending.current=false;if(mounted.current)setSaving(false);}
  }

  async function resume(entry) {
    if(pending.current) return;
    pending.current=true;setSaving(true);setDialogError("");
    try {await openAttempt(entry);}
    catch (reason) {
      if(mounted.current) {
        setDialogError(reason.message);
        await refreshDrafts();
      }
    } finally {pending.current=false;if(mounted.current)setSaving(false);}
  }

  function suspend(reason, leaving=false) {
    const attempt=run.current;
    if(!attempt || attempt.ended || attempt.suspended) return;
    attempt.suspended=true;
    attempt.epoch++;
    attempt.interrupted = true;
    cancel.current?.();
    stopClock(attempt);
    attempt.events.length=attempt.validThrough;
    if(!leaving) {
      setCompleted(attempt.validThrough);setVisible(false);setTrial(0);
      setPauseReason(reason);setDialogError("");
      setPhase(reason==="exit"?"exiting":"paused");
    }
    // Keep the completed tasks safe even if the browser navigates away.
    persist(attempt,leaving).catch(reason=>{
      if(mounted.current && !leaving && run.current===attempt && attempt.suspended) setDialogError(reason.message);
      return false;
    });
  }

  async function leaveLater() {
    if(pending.current) return;
    pending.current=true;setSaving(true);setDialogError("");
    const attempt=run.current;
    try {
      await persist(attempt);
      attempt.release?.();
      run.current=null;
      await refreshDrafts();
      if(linked) onDone?.();
      else setPhase("landing");
    } catch (reason) {if(mounted.current)setDialogError(reason.message);}
    finally {pending.current=false;if(mounted.current)setSaving(false);}
  }

  async function restartTask() {
    if(pending.current) return;
    pending.current=true;setSaving(true);setDialogError("");
    const attempt=run.current;
    try {await persist(attempt);}
    catch (reason) {if(mounted.current)setDialogError(reason.message);return;}
    finally {pending.current=false;if(mounted.current)setSaving(false);}
    if(!mounted.current || run.current!==attempt) return;
    const count=completedFocusTasks(attempt.validThrough,attempt.version);
    attempt.suspended=false;
    setTask(Math.min(count,2));setTrial(0);setVisible(false);
    if(count===3) {
      attempt.ended=true;
      const next=recordFor(attempt);
      setRecord(next);setPhase("results");finish(next);
    } else setPhase("instructions");
  }

  async function discardAttempt(attemptId, revision, active=false) {
    if(pending.current) return;
    pending.current=true;setSaving(true);setDialogError("");
    let release;
    try {
      if(!active) {
        release=await acquireAttempt(attemptId);
        if(!release) throw new Error("This assessment is already open in another tab.");
      }
      await discardFocusCheckpoint(attemptId,revision);
      setDrafts(items=>items.filter(item=>item.attempt_id!==attemptId));
      setDiscard(null);
      if(active) {
        run.current?.release?.();
        run.current=null;setRecord(null);setError("");
        if(linked) onDone?.();
        else setPhase("landing");
      }
    } catch(reason) {if(mounted.current)setDialogError(reason.message);}
    finally {release?.();pending.current=false;if(mounted.current)setSaving(false);}
  }

  useEffect(()=>{
    if(!focused) return;
    const leave=()=>suspend("navigation",true);
    window.addEventListener("pagehide",leave);
    return ()=>{
      window.removeEventListener("pagehide",leave);
      leave();
    };
  },[focused]);

  useEffect(()=>{
    if(phase!=="trial" || !trial) return;
    const attempt=run.current;
    const trialTask=task.key==="saat"&&attempt.version===RESEARCH_FOCUS_VERSION
      ? {...task,window:researchSaatWindow(attempt.events,trial)} : task;
    let onset=null,response=null,ended=false,timer,hideTimer,gapTimer,frame,confirmFrame;
    setVisible(false);
    const interrupt = () => suspend("automatic");
    const onVisibility = () => { if (document.hidden) interrupt(); };
    if (document.hidden || !document.hasFocus()) {
      interrupt();
      return;
    }
    document.addEventListener("visibilitychange", onVisibility);
    window.addEventListener("blur", interrupt);
    function settle() {
      if(ended || attempt.ended || attempt.suspended) return;
      if (document.hidden || !document.hasFocus()) {
        interrupt();
        return;
      }
      ended=true;input.current=null;clearTimeout(timer);clearTimeout(hideTimer);setVisible(false);
      attempt.events.push(focusEvent(trialTask,trial,onset,response,false,attempt.version));
      setCompleted(attempt.events.length);
      if(trialIndex+1<attempt.plans[taskIndex].length) {
        gapTimer=setTimeout(()=>{
          if(!attempt.suspended) setTrial(trialIndex+1);
        },task.gap ?? 0);
        return;
      }
      attempt.validThrough=attempt.events.length;
      stopClock(attempt);
      setPhase("checkpoint");
      const epoch=attempt.epoch;
      persist(attempt).then(()=>{
        if(!mounted.current || attempt.suspended || attempt.epoch!==epoch || run.current!==attempt) return;
        if(taskIndex+1<TASKS.length) {
          setTask(taskIndex+1);setTrial(0);setPhase("instructions");
        } else {
          attempt.ended=true;
          const next=recordFor(attempt);
          setRecord(next);setPhase("results");finish(next);
        }
      }).catch(reason=>{
        if(!mounted.current || attempt.suspended || attempt.epoch!==epoch || run.current!==attempt) return;
        setTask(Math.min(taskIndex+1,2));
        suspend("manual");
        setDialogError(reason.message);
      });
    }
    function respond(value,method) {
      const at=performance.now();
      if(ended || onset===null || response || at-onset>trialTask.window) return;
      if (document.hidden || !document.hasFocus()) {
        interrupt();
        return;
      }
      response={value,method,at};
      if(task.key!=="saat") settle();
    }
    function clear() {
      clearTimeout(timer);clearTimeout(hideTimer);clearTimeout(gapTimer);cancelAnimationFrame(frame);cancelAnimationFrame(confirmFrame);
      ended=true;input.current=null;
    }
    cancel.current=clear;
    const keydown=event=>{
      const value=task.key==="saat" && event.code==="Space"?"respond"
        : task.key!=="saat" && event.code==="ArrowLeft"?"left"
        : task.key!=="saat" && event.code==="ArrowRight"?"right":null;
      if(!value || event.altKey || event.ctrlKey || event.metaKey || event.target.closest?.(".focus-exit")) return;
      event.preventDefault();
      if(!event.repeat) respond(value,"keyboard");
    };
    document.addEventListener("keydown",keydown);
    timer=setTimeout(()=>{
      frame=requestAnimationFrame(()=>{
        setVisible(true);
        confirmFrame=requestAnimationFrame(()=>{
          if(ended) return;
          onset=performance.now();input.current=respond;
          timer=setTimeout(settle,trialTask.window);
          if(task.display) hideTimer=setTimeout(()=>setVisible(false),Math.min(task.display,trialTask.window));
        });
      });
    },task.fixation);
    return () => {
      clear();
      cancel.current=null;
      document.removeEventListener("keydown",keydown);
      document.removeEventListener("visibilitychange",onVisibility);
      window.removeEventListener("blur",interrupt);
    };
  },[phase,trialIndex,taskIndex]);

  function done(startAnalysis=false) {
    if(saving || record && !run.current?.saved) return;
    leaveResults(startAnalysis===true);
  }
  function leaveResults(startAnalysis=false) {
    run.current?.release?.();
    run.current=null;
    refreshDrafts();
    if(linked || parent) onDone?.({autoStart: linked && startAnalysis===true});
    else {setPhase("landing");setRecord(null);setError("");}
  }
  const pick=(value,event)=>input.current?.(value,event.type==="click" ? "keyboard_button" : event.pointerType || "pointer");
  const press=value=>({onPointerDown:event=>{if(event.isPrimary && event.button===0) pick(value,event);},
    onClick:event=>{if(event.detail===0) pick(value,event);}});

  const completedTasks=completedFocusTasks(run.current?.validThrough ?? 0,run.current?.version);
  const restartName=TASKS[completedTasks]?.label;
  if(focused) return <div className="focus-environment">
    <header><FocusBrand/><TaskProgress completed={completedTasks} active={taskIndex}/>
      <div className="focus-header-actions">
        <button className="focus-exit focus-link" onClick={()=>suspend("manual")}><Pause size={15}/> Pause</button>
        <button className="focus-exit focus-link" onClick={()=>suspend("exit")}>Exit assessment</button>
      </div>
    </header>
    {phase==="checkpoint" ? <p className="focus-checkpoint-status" role="status">Saving completed task…</p> :
      phase==="paused" || phase==="exiting" ? <Dialog key={phase} onDismiss={phase==="exiting" && !saving ? restartTask : undefined} label={phase==="exiting"?"Leave assessment?":pauseReason==="automatic"?"Assessment paused":"Take a moment."}>
        <Pause size={27} className="focus-pause-icon" aria-hidden="true"/>
        <h2>{phase==="exiting"?"Leave assessment?":pauseReason==="automatic"?"Assessment paused":"Take a moment."}</h2>
        {phase==="exiting" ? <p>Leaving will discard this unfinished cognitive assessment.{linked?" Your EEG and MRI recordings will remain saved.":""}</p> :
          <><p>{pauseReason==="automatic"?"This task paused when you left the active window. ":""}{!restartName
            ? "Your completed tasks are saved for your report." : `Restart ${restartName} to continue. Your completed tasks remain saved.`}</p>
            <TaskProgress completed={completedTasks}/></>}
        {dialogError && <p role="alert">{dialogError}</p>}
        <div className="focus-actions">
          <button className="focus-primary" disabled={saving} onClick={restartTask}>{!restartName?"Finish assessment":`Restart ${restartName}`}</button>
          {phase==="exiting"
            ? <button className="focus-secondary" disabled={saving} onClick={()=>discardAttempt(run.current.id,run.current.revision,true)}>Discard assessment</button>
            : <button className="focus-secondary" disabled={saving} onClick={leaveLater}>Continue later</button>}
        </div>
        {phase==="paused" && <button className="focus-link focus-detail" disabled={saving} onClick={()=>{setDialogError("");setPhase("exiting");}}>Exit assessment</button>}
      </Dialog> :
      phase==="instructions" ? <Dialog label={lessons[taskIndex][1]} onDismiss={()=>suspend("exit")}>
      <StimulusArt task={taskIndex}/>
      <p className="focus-kicker">{lessons[taskIndex][0]}</p><h2>{lessons[taskIndex][1]}</h2>
      <p>{lessons[taskIndex][2]}</p><p className="focus-detail">{lessons[taskIndex][3]}</p>
      <div className="focus-actions"><button className="focus-secondary" onClick={()=>suspend("exit")}>Exit assessment</button>
        <button className="focus-primary" autoFocus onClick={()=>{
          run.current.clock=performance.now();
          setPhase("trial");
        }}>{taskIndex===0?"Begin":"Continue"}</button></div>
    </Dialog> : <>
      <AssessmentProgress startedAt={run.current.clock} priorElapsed={run.current.elapsed} completed={completed}
        taskCompleted={completed-run.current.plans.slice(0,taskIndex).reduce((count,plan)=>count+plan.length,0)}
        taskTotal={run.current.plans[taskIndex].length} total={run.current.plans.reduce((count,plan)=>count+plan.length,0)}/>
      <div className="focus-stage">
      {task.key==="saat" ? <>
        <div className="focus-target-field" aria-label={visible?`Symbol in the ${trial.stimulus_position} half`:"Stimulus field"}>
          {visible && <span data-position={trial.stimulus_position}/>}
        </div>
        <button className="focus-response" {...press("respond")}>Respond</button><p>Space or Respond</p>
      </> : task.key==="flanker" ? <>
        <div className="focus-arrows">{visible?Array.from({length:5},(_,i)=>
          <span key={i}>{(i===2?trial.target_direction:trial.flanker_direction)==="left"?"←":"→"}</span>):"+"}</div>
        <div className="focus-responses"><button className="focus-response" {...press("left")}>← Left</button><button className="focus-response" {...press("right")}>Right →</button></div>
        <p>Left or right arrow</p>
      </> : <>
        <div className="focus-sort">{visible ? <>Match by <strong>{trial.current_rule}</strong><Shape color={trial.stimulus_color} shape={trial.stimulus_shape}/></> : "+"}</div>
        <div className="focus-responses"><button className="focus-response" aria-label="Left, amber circle" {...press("left")}><Shape color="amber" shape="circle"/></button>
          <button className="focus-response" aria-label="Right, blue triangle" {...press("right")}><Shape color="blue" shape="triangle"/></button></div>
        <p>Left or right arrow</p>
      </>}
    </div></>}
  </div>;
  return <section className="focus-landing">
    <h1>Cognitive assessment</h1><p>Explore your attention, response control and cognitive flexibility.</p>
    <section className="focus-hero">
      <div><FocusBrand className="focus-kicker"/><h2>Focus. Respond. Adapt.</h2>
        <p>One continuous assessment exploring how you focus, respond and adapt.</p>
        {linked && <p className="focus-detail">Part of your current multimodal analysis.</p>}
        {!linked && !activeDraft && <label className="focus-detail focus-reuse-age">
          Participant age (years)
          <input type="number" min="5" max="120" step="any" inputMode="decimal"
            value={cognitiveAge} onChange={event=>{setCognitiveAge(event.target.value);setGuardian(false);setAssent(false);setAuthorized(false);setPdfEmailAuthorized(false);}}/>
        </label>}
        {!linked && !activeDraft && minor && <fieldset className="focus-detail" style={{display:"grid",gap:8,border:"1px solid #cad8cf",borderRadius:10,padding:12}}><legend>Parent or guardian permission</legend>
          <label><input type="checkbox" checked={guardian} onChange={e=>setGuardian(e.target.checked)}/> I am the parent or legal guardian managing this account and give permission for this assessment and storage of the results.</label>
          <label><input type="checkbox" checked={assent} onChange={e=>setAssent(e.target.checked)}/> The child understands the activity, agrees to participate and can stop at any time.</label>
          <label><input type="checkbox" checked={authorized} onChange={e=>setAuthorized(e.target.checked)}/> I confirm that this use is authorized under the applicable research and privacy requirements.</label>
        </fieldset>}
        {!linked && !activeDraft && autoReportEmail && cognitiveAge.trim()!=="" &&
          <label className="focus-detail"><input type="checkbox" checked={pdfEmailAuthorized} onChange={event=>setPdfEmailAuthorized(event.target.checked)}/>
            {minor ? "Request the cognitive PDF at my verified account address. Guardian permission for the assessment is not permission to email the PDF. A secure link is used unless document-delivery authorization is independently verified."
              : "This is my own assessment. I authorize emailing the cognitive PDF to my verified account address."}
          </label>}
        <button className="focus-primary" disabled={saving || (!linked && !activeDraft && minor && !(guardian && assent && authorized))} onClick={start}>{saving?"Preparing…":activeDraft?"Continue assessment":"Start assessment"} <ArrowRight size={17}/></button>
        <small>130 research trials · About 3–5 minutes</small>
      </div>
      <StimulusArt/>
    </section>
    <p className="focus-detail">Research use only. Results and trial responses are saved to your account.</p>
    {!linked && <>
      <p className="focus-detail">{minor
        ? "A guardian must manage this assessment. Cross-assessment reuse is restricted for minors."
        : "Starting confirms you are taking the assessment yourself and agree to take part."}</p>
      <details className="focus-detail"><summary>Report privacy and notifications</summary>
        <p>Reports are saved to your account. If notifications are on in Account Settings, your verified address receives a notification when delivery is available. PDF email requires separate authorization for the exact recipient and records. Without it, email contains a secure report link.</p>
      </details>
    </>}
    {linked && phase!=="results" && <button className="focus-link" onClick={onDone}>Back to analysis</button>}
    {phase!=="results" && error && <p role="alert">{error}</p>}
    {!linked && <InProgress entries={drafts} onContinue={entry=>{
      if(entry.mode==="multimodal") onResumeLinked?.(entry.assessment_id);
      else {setDialogError("");setRecovery(entry);}
    }}
      onDiscard={entry=>{setDialogError("");setDiscard(entry);}}/>}
    {draftError && <p className="focus-detail" role="status">{draftError} <button className="focus-link" onClick={refreshDrafts}>Retry</button></p>}
    {recovery && <Dialog label="Pick up where you left off." onDismiss={()=>{if(!saving)setRecovery(null);}}>
      <h2>Pick up where you left off.</h2>
      <p>{recovery.completed_tasks===3?"All tasks are saved. Finish to prepare your report."
        : `Your completed tasks are saved. Continue by restarting ${TASKS[recovery.completed_tasks].label}.`}</p>
      {dialogError && <p role="alert">{dialogError}</p>}
      <div className="focus-actions"><button className="focus-secondary" disabled={saving} onClick={()=>setRecovery(null)}>Cancel</button>
        <button className="focus-primary" disabled={saving} onClick={()=>resume(drafts.find(item=>item.attempt_id===recovery.attempt_id) || recovery)}>
          {recovery.completed_tasks===3?"Finish assessment":`Restart ${TASKS[recovery.completed_tasks].label}`}</button></div>
    </Dialog>}
    {discard && <Dialog label="Discard assessment?" onDismiss={()=>{if(!saving)setDiscard(null);}}>
      <h2>Discard assessment?</h2>
      <p>Your unfinished cognitive assessment will be discarded.{discard.mode==="multimodal"?" Your EEG and MRI recordings will remain saved.":""}</p>
      {dialogError && <p role="alert">{dialogError}</p>}
      <div className="focus-actions"><button className="focus-secondary" disabled={saving} onClick={()=>setDiscard(null)}>Cancel</button>
        <button className="focus-primary" disabled={saving} onClick={()=>discardAttempt(discard.attempt_id,discard.revision)}>Discard assessment</button></div>
    </Dialog>}
    {phase==="results" && <Results data={data} assessmentId={record?.assessment_session_id || parent?.session_id} linked={linked} pdf={pdf} saving={saving} error={error}
      onRetry={()=>finish(record)} onDiscard={record && !run.current?.saved && error && !saving ? leaveResults : undefined} onDownload={()=>downloadCognitiveReport(record?.assessment_session_id || parent.session_id,pdf).catch(reason=>setError(reason.message))} onDone={done}/>}
  </section>;
}

function Shape({color,shape}) {
  return <span className="focus-shape" data-color={color} data-shape={shape} aria-label={`${color} ${shape}`}/>;
}

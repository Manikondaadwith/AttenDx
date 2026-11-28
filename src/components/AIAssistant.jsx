import { useEffect, useRef, useState } from "react";
import { Bot, X, MessageCircle, Minus, Maximize2 } from "lucide-react";
import "./AIAssistant.css";
import ScoutChat from "./ScoutChat.jsx";
import { fetchScoutStatus } from "../api.js";

const PAGE_HELP = {
  "Account Access":"Help a first-time user sign in or create an account. On the sign-in screen, Create an account opens email verification. Enter an email and choose Send verification code; enter the six-digit code received by email and choose Verify code; then set and confirm a password and choose Create account. The code expires in 10 minutes; Resend code and Change email are available on the code screen. Sign in uses the registered email and password.",
  Workspace:"The dashboard guides the active assessment through EEG, MRI and behavioral tasks. Behavioral Assessment opens the task-only path.",
  Dashboard:"The Workspace overview shows summary counts and recent sessions. New Assessment starts a guided participant session.",
  Participants:"Search participant IDs, create a new pseudonymous participant, open a participant record, view its sessions, or start another session. Participant IDs are not names.",
  "New Assessment":"The guided flow has participant selection, consent, resting-state EEG upload, T1-weighted MRI upload, Focus and Rule Shift tasks, then input readiness. Explain the current step and the next action shown on screen.",
  "EEG Upload":"The EEG step accepts .edf, .set, and .mat files up to 200 MB. Choose a file and use Upload and check file. Structural checks do not assess signal quality. EDF and embedded MATLAB v5 EEG matrices can provide a first-channel RMS amplitude timeline; .set files that reference a separate .fdt file and unsupported MAT structures may not provide a waveform.",
  "MRI Upload":"The MRI step accepts NIfTI .nii and .nii.gz files up to 200 MB. Choose a file and use Upload and check file. The app checks structure and metadata; it does not perform radiology interpretation or scientific MRI processing.",
  "Cognitive Assessment":"The behavioral step has two short browser activities: Focus (Flanker) and Rule Shift (Card Sort). Complete both in the same session. Their descriptive trial measurements are saved with that session and are not diagnostic or standardized clinical scores.",
  "Cognitive Test":"Explain the active Focus or Rule Shift browser task based on the current workflow step. Help the user follow the on-screen task instructions; do not coach answers or claim the task diagnoses ADHD.",
  Analysis:"An exploratory report is opened after a session has EEG, MRI and completed behavioral data. It may show an EDF signal timeline, three MRI intensity slices, and saved behavioral task summaries. It does not classify or diagnose ADHD; EEG/MRI processing and clinical interpretation are not configured.",
  "Analysis History":"This page lists saved completed exploratory reports. Choose View report to reopen one. A report is a saved snapshot; rerunning analysis creates a new report entry.",
  "Participant Assessment":"This screen summarizes one participant session, file validation states, consent state, behavioral measurements, and available analysis. Use its buttons to manage uploads, continue tasks, or open a report.",
};

const WORKFLOW_GUIDE = {
  account_access:["Sign in with the registered email and password.","To create an account, choose Create account, enter an email, request the verification code, enter the six-digit code from email, then set a password."],
  workspace:["New Assessment starts a guided session.","Participants opens participant records.","Analysis History opens saved exploratory reports."],
  assessment:["Choose New Assessment, then Create assessment session after selecting or creating a pseudonymous participant.","Record participant acknowledgement before uploading. For an adult, the participant acknowledges; for a minor, guardian acknowledgement and child assent are required.","Upload the EEG file, then the structural MRI file. Each file has a 200 MB limit.","Complete Focus and Rule Shift for the three-modality report. Focus asks the participant to identify the central direction while ignoring surrounding distractions; Rule Shift asks them to follow changing sorting rules.","Choose Run analysis when the EEG file, MRI file and completed behavioral tasks are all saved for this session. The server saves the report and emails the account."],
  report:["The EEG chart shows a first-channel amplitude envelope across the recording when samples can be decoded. It is relative signal energy, not a probability or event detector.","The MRI section shows central grayscale slices in axial, coronal, and sagittal planes plus image metadata.","The behavioral section reports the saved Focus and Rule Shift task measurements.","Reports are descriptive research outputs, not ADHD screening, diagnosis, or clinical interpretation."],
  account_menu:"The account menu at the bottom of the navigation includes Log out.",
};

function makeContext({page,workflow={},reports=[],report=null}) {
  const active = workflow.activeSession;
  return JSON.stringify({
    application:"AttenDx",
    purpose:"Help a new user understand and operate the AttenDx website. The assistant cannot click controls or inspect files that are not represented in the supplied current page and session data.",
    current_page:page,
    user_paths: {recordings:"Dashboard: upload EEG, then MRI, then complete Focus and Rule Shift in the same session. Run three-modality analysis. View the report and download its PDF in Analysis History. The server emails the PDF to the verified account and shows delivery status.", tasks_only:"Choose Behavioral Assessment or Open tasks. No EEG or MRI is needed. Complete Focus and Rule Shift to see the metrics dialog. No multimodal report or report email is created for tasks alone."},
    current_page_help:PAGE_HELP[page] || PAGE_HELP.Dashboard,
    current_account_stage:page === "Account Access" ? workflow.accountStage || null : null,
    current_account_screen:page === "Account Access" ? workflow.accountTitle || null : null,
    current_workflow_step:page === "New Assessment" ? workflow.step || null : null,
    current_workflow_step_title:page === "New Assessment" ? workflow.stepTitle || null : null,
    full_navigation_guide:WORKFLOW_GUIDE,
    session:active ? {  status:active.status, eeg:(active.assets||[]).filter(item=>item.modality==="eeg").map(item=>item.validation_status), mri:(active.assets||[]).filter(item=>item.modality==="mri").map(item=>item.validation_status), behavioral:active.behavioral?.status||"not started" } : null,
    report_count:reports.length,
    viewing_report:Boolean(report) || page === "Analysis",
    model:"No trained compatible multimodal model or inference implementation is configured.",
  });
}

export default function AIAssistant({ setPage, page, workflow, reports=[], report=null, user=null, hidden=false, openOnMount=false, topics=null, reportKey=null }) {
  const [open,setOpen]=useState(false);
  const [minimized,setMinimized]=useState(false);
  const [availability,setAvailability]=useState("checking");
  const [position,setPosition]=useState(null);
  const drag=useRef(null);
  const panel=useRef(null);
  const header=useRef(null);
  const clamp=(left,top)=>{
    const rect=panel.current?.getBoundingClientRect();
    const width=rect?.width||370, height=rect?.height||460;
    return { left:Math.max(8,Math.min(window.innerWidth-width-8,left)), top:Math.max(8,Math.min(window.innerHeight-height-8,top)) };
  };
  function openScout(){
    const width=Math.min(370,window.innerWidth-16), height=Math.min(460,window.innerHeight-16);
    setPosition({left:Math.max(8,window.innerWidth-width-24),top:Math.max(8,window.innerHeight-height-24)});
    setOpen(true);setMinimized(false);
  }
  function closeScout(){setOpen(false);setMinimized(false);setPosition(null);drag.current=null;}
  function minimizeScout(){setOpen(false);setMinimized(true);setPosition(null);drag.current=null;}
  function startDrag(event){
    if(event.button!==undefined&&event.button!==0)return;
    if(event.target.closest("button"))return;
    event.preventDefault();
    const rect=panel.current.getBoundingClientRect();
    drag.current={pointerId:event.pointerId,x:event.clientX,y:event.clientY,left:rect.left,top:rect.top};
    event.currentTarget.setPointerCapture(event.pointerId);
    document.body.classList.add("scout-dragging");
  }
  function moveDrag(event){
    if(!drag.current||drag.current.pointerId!==event.pointerId)return;
    const d=drag.current;
    setPosition(clamp(d.left+event.clientX-d.x,d.top+event.clientY-d.y));
  }
  function endDrag(event){
    if(!drag.current||drag.current.pointerId!==event.pointerId)return;
    drag.current=null; document.body.classList.remove("scout-dragging");
    if(header.current?.hasPointerCapture(event.pointerId))header.current.releasePointerCapture(event.pointerId);
  }
  useEffect(()=>{ if(openOnMount) openScout(); },[openOnMount,reportKey]);
  useEffect(()=>{
    if(!open) return;
    let active=true;
    setAvailability("checking");
    fetchScoutStatus().then(status=>{if(active)setAvailability(status.configured?"available":"unavailable");});
    return ()=>{active=false;};
  },[open]);
  useEffect(()=>{
    if(!open||!position)return;
    const resize=()=>setPosition(current=>current?clamp(current.left,current.top):current);
    window.addEventListener("resize",resize);
    return ()=>window.removeEventListener("resize",resize);
  },[open,position]);
  useEffect(()=>{
    if(!open||window.innerWidth>560)return;
    const prior=document.body.style.overflow;
    document.body.style.overflow="hidden";
    return ()=>{document.body.style.overflow=prior;};
  },[open]);
  const context=topics ? JSON.stringify({current_page:page,
    user_paths: {recordings:"Dashboard: upload EEG, then MRI, then complete Focus and Rule Shift in the same session. Run three-modality analysis. View the report and download its PDF in Analysis History. The server emails the PDF to the verified account and shows delivery status.", tasks_only:"Choose Behavioral Assessment or Open tasks. No EEG or MRI is needed. Complete Focus and Rule Shift to see the metrics dialog. No multimodal report or report email is created for tasks alone."}, report_guide:topics}) : makeContext({page,workflow,reports,report});
  const conversationKey=reportKey ? `report:${reportKey}` : `user:${user?.userId||"visitor"}:workspace`;
  return <>
    <section ref={panel} className="assistant-window scout-assistant-window" aria-label="Scout assistant" hidden={!open||hidden} style={position?{left:position.left,top:position.top,right:"auto",bottom:"auto"}:undefined}>
      <header ref={header} className="scout-panel-header" onPointerDown={startDrag} onPointerMove={moveDrag} onPointerUp={endDrag} onPointerCancel={endDrag}>
        <span className="bot-icon"><Bot size={19}/></span>
        <div><strong>Scout</strong><small>AttenDx Application Assistant</small></div>
        <div className="scout-panel-controls"><button className="scout-panel-control" type="button" onClick={minimizeScout} aria-label="Minimize Scout" title="Minimize Scout"><Minus size={17}/></button></div>
      </header>
      <ScoutChat key={conversationKey} topics={topics} step={workflow?.step} siteContext={context} page={page} conversationKey={conversationKey} available={availability!=="unavailable"}/>
    </section>
    {!open && minimized && !hidden && <button className="scout-minimized" type="button" onClick={openScout} aria-label="Restore Scout" title="Restore Scout"><MessageCircle size={17}/><span>Scout</span><Maximize2 size={14}/></button>}
    {!open && !minimized && !hidden && <button className="assistant-fab" type="button" onClick={openScout} aria-label="Open Scout assistant" title="Open Scout assistant"><MessageCircle size={21}/><span>Scout</span></button>}
  </>;
}

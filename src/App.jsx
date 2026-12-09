import { pilotAuthUrl } from "./services/pilotAuthUrl.js";
import { amoebaSessionKey, clearAmoebaWindow } from "./services/amoebaWindow.js";
import { clearSignupDraft } from "./services/signupDraft.js";
import { lazy, Suspense, useCallback, useEffect, useRef, useState } from "react";
import { ArrowUpRight, Layers, X } from "lucide-react";
import AccountSettings from "./components/AccountSettings.jsx";
import Login from "./pages/Login.jsx";
import { analysisStatusLabel, reportDeliveryInProgress } from "./services/reportDeliveryState.js";
import { reportHref } from "./pages/multimodalState.js";
import { analysisJobLinkTarget, preserveAssessmentOnSignIn, reportLinkKey, reportLinkTarget } from "./services/reportLinks.js";
import { useMultimodalJobs } from "./services/useMultimodalJobs.js";
import Overview, { StartButton, WorkspaceLoading, cognitiveHistory } from "./pages/Overview.jsx";
import { WorkspaceSidebar, WorkspaceTopbar } from "./components/WorkspaceNavigation.jsx";
import ConsentForm from "./components/ConsentForm.jsx";
import WorkspaceSetup from "./components/WorkspaceSetup.jsx";
import Help from "./pages/Help.jsx";
import WorkspaceTour from "./components/WorkspaceTour.jsx";
import { pendingTour, rememberTour } from "./components/workspaceTour.js";
import { createWorkspaceAnalysis, getAssessmentEmailPreference, setAssessmentEmailPreference, getAnalysisJob, getAssessmentSession, getOnboarding, listClassificationReports, loadResearchWorkspace, recordConsent, clearReportCache, prefetchMultimodal, prefetchAnalysisReport, getMultimodal, invalidateMultimodal } from "./services/participantRepository.js";
import "./pages/workspace.css";

const loadMultimodal = () => import("./pages/Multimodal.jsx");
const loadReports = () => import("./pages/Reports.jsx");
const loadFocus = () => import("./pages/AttenDxFocus.jsx");
const loadEvidenceBrief = () => import("./pages/EvidenceBrief.jsx");
const Multimodal = lazy(loadMultimodal);
const AttenDxFocus = lazy(loadFocus);
const SavedCognitiveReport = lazy(() => loadFocus().then(module => ({default:module.SavedCognitiveReport})));
const ReportPdfLink = lazy(() => import("./pages/ReportPdfLink.jsx"));
const loadAnalysis = () => import("./pages/Analysis.jsx");
const Analysis = lazy(loadAnalysis);
const Reports = lazy(loadReports);
const WorkspaceAmoeba = lazy(() => import("./components/WorkspaceAmoeba.jsx"));
const EvidenceBrief = lazy(loadEvidenceBrief);

const workspaceImports = {
  "Multimodal analysis": loadMultimodal,
  "Analysis History": loadReports,
  Analysis: loadAnalysis,
  "Cognitive assessment": loadFocus,
  "Cognitive report": loadFocus,
  "Research Brief": loadEvidenceBrief,
};

function prefetchWorkspacePage(page) {
  workspaceImports[page]?.().catch(() => {});
}

const routes = {
  multimodal: "Multimodal analysis", cognitive: "Cognitive assessment", history: "Analysis History",
  help: "Help & guidance", settings: "Account settings", consent: "Consent", tasks: "Tasks",
  "multimodal-tasks": "Multimodal tasks",
};
const pageKeys = Object.fromEntries(Object.entries(routes).map(([key,page])=>[page,key]));

function targetFromUrl() {
  const params = new URLSearchParams(window.location.search);
  if (params.has("research-brief")) return {page:"Research Brief", id:null};
  const report = reportLinkTarget(params);
  if (report) return report;
  const job = analysisJobLinkTarget(params);
  if (job) return job;
  const route = params.get("workspace");
  return {page:Object.hasOwn(routes,route) ? routes[route] : "Overview", id:params.get("analysis")};
}

function SignedIn({account, onSignOut, onSessionExpired}) {
  // ATTENDX_AUTO_ANALYSIS_V1
  const [target, setTarget] = useState(targetFromUrl);
  const [tourActive,setTourActive]=useState(()=>pendingTour(account.userId,localStorage));
  const [autoAnalysisRequest, setAutoAnalysisRequest] = useState(null);
  const [initialCollection,setInitialCollection]=useState(null);
  const [loadedReport,setLoadedReport]=useState(null);
  const [liveView,setLiveView]=useState(null);
  const updateLiveStage=useCallback((id,stage)=>setLiveView(old=>old?.id===id&&old?.stage===stage?old:{id,stage}),[]);
  useEffect(()=>()=>clearReportCache(),[]);
  const reportEmailKey=`attendx-auto-report-email:${account.userId}`;
  // Report explanations remain on-device; never send private report context to Groq.
  const [autoReportEmail,setAutoReportEmail] = useState(() => localStorage.getItem(reportEmailKey) !== "off");
  const [emailPreferenceBusy,setEmailPreferenceBusy] = useState(true);
  const [emailPreferenceError,setEmailPreferenceError] = useState("");
  const preferenceWrite = useRef(false);
  useEffect(()=>{
    const controller = new AbortController();
    const load = async () => {
      try {
        const localOff = localStorage.getItem(reportEmailKey) === "off";
        const result = localOff ? await setAssessmentEmailPreference(false,true,controller.signal)
          : await getAssessmentEmailPreference(controller.signal);
        if (controller.signal.aborted) return;
        if (typeof result.enabled !== "boolean") throw new Error("Preference response unavailable.");
        if (localOff) localStorage.removeItem(reportEmailKey);
        setAutoReportEmail(result.enabled);
      } catch {
        if (!controller.signal.aborted) setEmailPreferenceError("Could not verify your account email preference. Existing email restrictions remain in effect.");
      } finally { if (!controller.signal.aborted) setEmailPreferenceBusy(false); }
    };
    void load();
    return () => controller.abort();
  },[reportEmailKey]);
  async function changeAutoReportEmail(enabled) {
    if (preferenceWrite.current || emailPreferenceBusy) return;
    preferenceWrite.current = true;
    setEmailPreferenceBusy(true);setEmailPreferenceError("");
    // Fail safe if a browser becomes disconnected during an opt-out.
    if (!enabled) {
      localStorage.setItem(reportEmailKey,"off");
      setAutoReportEmail(false);
    }
    try {
      const result = await setAssessmentEmailPreference(enabled);
      if (typeof result.enabled !== "boolean") throw new Error("Preference response unavailable.");
      localStorage.removeItem(reportEmailKey);
      setAutoReportEmail(result.enabled);
    } catch {
      setEmailPreferenceError(enabled ? "Could not turn on report emails. Try again."
        : "Could not save this setting across devices. New assessments started here will keep report emails off.");
    } finally { preferenceWrite.current=false;setEmailPreferenceBusy(false); }
  }
  const sessionRefreshes=useRef(new Map());
  const {page,id,kind,attemptId} = target;
  const [workspace, setWorkspace] = useState(null);
  const [entry, setEntry] = useState(null);
  const [attempt, setAttempt] = useState(0);
  const [entryError, setEntryError] = useState("");
  const [reportError, setReportError] = useState("");
  const reportsFetchedAt = useRef(null);
  const contentArea = useRef(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const pending = useRef(false);
  const [job, setJob] = useState(null);
  const [pollError, setPollError] = useState("");
  const [menu, setMenu] = useState(false);
  const [collapsed, setCollapsed] = useState(()=>localStorage.getItem("attendx-sidebar-collapsed")==="true");
  const [mobile, setMobile] = useState(()=>window.innerWidth<=850);
  const [taskActive, setTaskActive] = useState(false);
  const active = workspace?.sessions.find(session=>session.session_id===id);
  const user = {...account, name:entry?.profile?.name || account.name};

  const navigate = useCallback((next, key=null, replace=false, nextAttempt=null) => {
    const url = new URL(window.location.href);
    for (const param of ["analysis-report", "cognitive-report", "download", "attempt", "analysis-job", "research-brief", "workspace", "analysis"]) url.searchParams.delete(param);
    url.hash = "";
    if(next==="Research Brief") url.searchParams.set("research-brief","");
    const reportKind = next === "Analysis" ? "multimodal" : next === "Cognitive report" ? "cognitive" : null;
    if(reportKind && key) url.searchParams.set(reportLinkKey(reportKind), key);
    if(reportKind === "cognitive" && nextAttempt) url.searchParams.set("attempt", nextAttempt);
    if(next==="Analysis progress" && key) url.searchParams.set("analysis-job",key);
    if(pageKeys[next]) {
      url.searchParams.set("workspace", pageKeys[next]);
      if (key) url.searchParams.set("analysis",key);
    }
    if(url.href!==window.location.href) window.history[replace?"replaceState":"pushState"]({}, "", url);
    prefetchWorkspacePage(next);
    if(next==="Analysis"&&key)prefetchAnalysisReport(key);
    if(next==="Multimodal analysis"&&key)prefetchMultimodal(key);
    setInitialCollection(null); setMenu(false); setError(""); setTarget({page:next,id:key,attemptId:reportKind === "cognitive" ? nextAttempt : null});
  },[]);
  useEffect(()=>{
    const back = ()=>{setInitialCollection(null);setMenu(false);setTarget(targetFromUrl());};
    const resize = ()=>{setMobile(window.innerWidth<=850); if(window.innerWidth>850) setMenu(false);};
    window.addEventListener("popstate",back);
    window.addEventListener("resize",resize);
    return ()=>{window.removeEventListener("popstate",back);window.removeEventListener("resize",resize);};
  },[]);
  useEffect(()=>{
    let current=true;
    setEntryError("");
    const workspaceRead = loadResearchWorkspace().then(data => ({data}), error => ({error}));
    (async()=>{
      const onboarding=await getOnboarding();
      if(!current) return;
      if(onboarding.complete){
        const {data, error} = await workspaceRead;
        if(!current) return;
        if(error) throw error;
        reportsFetchedAt.current = Date.now();
        setWorkspace(data);
      }
      setEntry(onboarding);
    })().catch(reason=>{if(current)setEntryError(reason.message);});
    return ()=>{current=false;};
  },[account.userId,attempt]);
  async function finishOnboarding(result) {
    // Only newly completed onboarding (or a previously interrupted tour in this browser)
    // starts the tour; existing accounts are not interrupted by deployment.
    const requested = result.tour_requested === true;
    rememberTour(account.userId,requested,localStorage);
    setWorkspace(await loadResearchWorkspace());
    reportsFetchedAt.current = Date.now();
    setEntry(result);
    navigate("Overview", null, true);
    setTourActive(requested);
  }
  useEffect(()=>{if(tourActive)for(const load of [loadMultimodal,loadFocus,loadReports,loadEvidenceBrief])load().catch(()=>{});},[tourActive]);
  const finishTour = useCallback(()=>{
    rememberTour(account.userId,false,localStorage);
    setTourActive(false);
    navigate("Overview",null,true);
  },[account.userId,navigate]);
  function mergeSession(session) {
    setWorkspace(current=>({...current,sessions:[session,...(current?.sessions||[]).filter(s=>s.session_id!==session.session_id)]}));
  }
  const refreshReports = useCallback(async () => {
    try {
      const reports = await listClassificationReports();
      reportsFetchedAt.current = Date.now();
      setWorkspace(data => data ? {...data, reports} : data);
      setReportError("");
    } catch (reason) {
      setReportError(reason.message);
    }
  },[]);
  const multimodalJobs = useMultimodalJobs(amoebaSessionKey(account.token), workspace?.sessions, refreshReports,
    page==="Multimodal analysis" ? id : null);
  const completedReportId=multimodalJobs.jobs[id]?.status==="completed"?multimodalJobs.jobs[id].report_id:null;
  useEffect(()=>{if(completedReportId){prefetchWorkspacePage("Analysis");prefetchAnalysisReport(completedReportId);}},[completedReportId]);
  useEffect(()=>{
    if(page!=="Analysis History" || !workspace) return;
    if (Date.now() - (reportsFetchedAt.current ?? 0) >= 20_000) refreshReports();
  },[page,!!workspace,refreshReports]);
  const pendingCognitiveMail=workspace?.sessions.filter(s=>s.analysis_job?.kind==="cognitive_mail"&&reportDeliveryInProgress(s.analysis_job)).map(s=>s.session_id).join(",")||"";
  const historyHasPendingMail = workspace?.reports.some(reportDeliveryInProgress);
  useEffect(()=>{
    if(page!=="Analysis History" || !pendingCognitiveMail) return;
    const poll=()=>{if(!document.hidden) pendingCognitiveMail.split(",").forEach(sessionId=>void refreshSession(sessionId));};
    const handle=window.setInterval(poll,10000);return ()=>window.clearInterval(handle);
  },[page,pendingCognitiveMail]);
  useEffect(() => {
    if (page !== "Analysis History" || !historyHasPendingMail) return;
    const timer = window.setInterval(() => {
      if (!document.hidden) void refreshReports();
    }, 5000);
    return () => window.clearInterval(timer);
  }, [page, historyHasPendingMail, refreshReports]);
  useEffect(()=>{
    if(page!=="Analysis progress" || !id || !workspace) return;
    let current=true;
    let timer;
    setJob(null);setPollError("");
    async function poll() {
      try{
        const state=await getAnalysisJob(id);
        if(!current) return;
        setJob(state);setPollError("");
        if(state.kind==="multimodal") {
        multimodalJobs.watch(state);
        navigate("Multimodal analysis",state.session_id,true);
        return;
      }
      if(state.status==="completed" && state.report_id) {
          navigate("Analysis",state.report_id,true);
          refreshReports();
          if(state.session_id) getAssessmentSession(state.session_id).then(mergeSession).catch(()=>{});
          return;
        }
        if(state.status==="failed") return;
      }catch(reason){if(!current)return;if(reason.status===401){onSessionExpired?.();return;}setPollError(reason.message);}
      timer=setTimeout(poll,1800);
    }
    poll();return ()=>{current=false;clearTimeout(timer);};
  },[page,id,!!workspace,navigate,refreshReports]);
  useEffect(()=>{
    if(!menu) return;
    const esc=event=>{if(event.key==="Escape")setMenu(false);};
    window.addEventListener("keydown",esc);
    return ()=>window.removeEventListener("keydown",esc);
  },[menu]);


  async function perform(action) {
    if (pending.current) return;
    pending.current=true;setBusy(true);setError("");
    try{await action();}catch(reason){setError(reason.message);}
    finally{pending.current=false;setBusy(false);}
  }
  async function createAnalysis(type, cognitiveAcknowledged=false, cognitiveAge=null, minorPermission=null) {
    const session = await createWorkspaceAnalysis(type,cognitiveAcknowledged,cognitiveAge,autoReportEmail,minorPermission);
    mergeSession(session);
    return session;
  }
  function start(type) {
    if (type==="cognitive") {navigate("Cognitive assessment");return;}
    if (type==="multimodal") {navigate("Multimodal analysis");return;}
    return perform(async()=>{
      const session = await createAnalysis(type);
      navigate(type==="multimodal" ? "Multimodal analysis" : "Consent", session.session_id);
    });
  }
  function resume(session) {
    navigate(session.consent_status==="acknowledged" ? "Tasks" : "Consent",session.session_id);
  }
  function saveConsent(consent) {
    return perform(async()=>{
      const result = await recordConsent(id,consent);
      const session = await getAssessmentSession(id);
      mergeSession(session);
      if(result.continue_allowed) navigate(session.analysis_type==="cognitive" ? "Tasks" : "Multimodal analysis",id,true);
    });
  }
  async function refreshSession(sessionId) {
    if(!sessionId) return;
    const sequence=(sessionRefreshes.current.get(sessionId)||0)+1;
    sessionRefreshes.current.set(sessionId,sequence);
    try {
      const next=await getAssessmentSession(sessionId);
      if(sessionRefreshes.current.get(sessionId)===sequence) mergeSession(next);
    } catch(reason) {if(sessionRefreshes.current.get(sessionId)===sequence)setError(reason.message);}
  }
  function mergeRecording(result) {
    const sessionId=result.session_id;
    sessionRefreshes.current.set(sessionId,(sessionRefreshes.current.get(sessionId)||0)+1);
    setWorkspace(current=>current ? {...current,sessions:current.sessions.map(session=>session.session_id===sessionId ? {
      ...session,status:"inputs_pending",assets:[...session.assets.filter(asset=>asset.modality!==result.modality),result],
    } : session)} : current);
  }
  useEffect(() => {
    if (page==="Consent" && active?.analysis_type==="multimodal") navigate("Multimodal analysis",id,true);
  },[active?.analysis_type,page,id,navigate]);
  const workspaceReady = Boolean(workspace && entry?.complete);
  useEffect(()=>{
    if(!workspaceReady) return;
    // Warm the most-used assessment screens after the workspace is usable.
    const warm=()=>{for(const load of [loadMultimodal,loadFocus,loadReports,loadAnalysis])load().catch(()=>{});const candidate=workspace.sessions.find(s=>s.analysis_type==="multimodal"&&! ["cancelled","completed"].includes(s.status)&&s.analysis_job?.status!=="completed");if(candidate)prefetchMultimodal(candidate.session_id);};
    if(window.requestIdleCallback) {const handle=window.requestIdleCallback(warm,{timeout:2500});return ()=>window.cancelIdleCallback(handle);}
    const handle=window.setTimeout(warm,700);return ()=>window.clearTimeout(handle);
  },[workspaceReady]);
  useEffect(()=>{
    if (!workspaceReady) return;
    window.scrollTo(0, 0);
    if (window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) return;
    const motion = contentArea.current?.animate?.(
      [{opacity:.75,transform:"translateY(3px)"},{opacity:1,transform:"translateY(0)"}],
      {duration:170,easing:"ease-out"},
    );
    return ()=>motion?.cancel();
  },[page,id,workspaceReady]);

  if(entryError) return <main className="session-checking"><p role="alert">Could not open your workspace. {entryError}</p><button className="primary-button" onClick={()=>setAttempt(n=>n+1)}>Retry</button><button className="text-button" onClick={onSignOut}>Sign out</button></main>;
  if(!entry) return <WorkspaceLoading/>;
  if(!entry.complete) return <WorkspaceSetup accountId={account.userId} onComplete={finishOnboarding} onSignOut={onSignOut}/>;
  const openReport=reportId=>navigate("Analysis",reportId);
  const resumableSession=workspace.sessions.find(s=>s.analysis_type==="multimodal"&&! ["cancelled","completed"].includes(s.status)&& (multimodalJobs.jobs[s.session_id]||s.analysis_job)?.status!=="completed");
  function pageIntent(next){prefetchWorkspacePage(next);if(next==="Multimodal analysis")prefetchMultimodal(resumableSession?.session_id);}
  const activeJob=multimodalJobs.jobs[id]||active?.analysis_job;
  const amoebaStage=page==="Analysis"?"report_ready":page==="Multimodal analysis"?(activeJob?.status==="running"?"processing":activeJob?.status==="completed"?"report_ready":activeJob?.status==="queued"?"queued":liveView?.id===id?liveView.stage:null):null;
  const openCognitive=(analysisId, cognitiveAttempt=null)=>navigate("Cognitive report",analysisId,false,cognitiveAttempt);
  const cognitiveSessions=cognitiveHistory(workspace.sessions,workspace.reports);
  const missing=<div className="ad-work-entry"><h2>Analysis unavailable</h2><p>Open an analysis from your workspace.</p><StartButton onClick={()=>navigate("Overview")}>Back to Overview</StartButton></div>;
  function chooseWorkspacePage(next) {
    if (next!=="Multimodal analysis") {navigate(next);return;}
    if (page===next && id && active && !["cancelled","completed"].includes(active.status) && (multimodalJobs.jobs[id]||active.analysis_job)?.status!=="completed") return;
    const resumable = workspace.sessions.filter(session => session.analysis_type==="multimodal" &&
      (!["cancelled","completed"].includes(session.status) && (multimodalJobs.jobs[session.session_id]||session.analysis_job)?.status!=="completed" && (session.analysis_job?.kind==="multimodal" ||
      (!session.assets.length || session.consent?.consent_version==="attendx-multimodal-permission-v1"))))
      .sort((left,right)=>right.updated_at-left.updated_at);
    navigate(next,resumable[0]?.session_id || null);
  }
  const isTaskPage=["Tasks","Multimodal tasks"].includes(page);
  const focusMode=(isTaskPage || page==="Cognitive assessment") && taskActive;
  const hasConsent=active?.consent_status==="acknowledged";
  const canRunLinkedTask=active?.analysis_type==="multimodal" &&
    active.consent?.consent_version==="attendx-multimodal-permission-v1" &&
    ["eeg","mri"].every(modality=>active.assets.some(asset=>asset.modality===modality &&
      asset.upload_status==="uploaded" && asset.validation_status==="passed"));
  const pages={
    "Account settings":<AccountSettings user={user} autoReportEmail={autoReportEmail} onAutoReportEmail={changeAutoReportEmail} emailPreferenceBusy={emailPreferenceBusy} emailPreferenceError={emailPreferenceError} onUpdated={setEntry} onDeleted={onSignOut} onClose={()=>navigate("Overview")}/>,
    Overview:<Overview name={user.name} sessions={workspace.sessions} reports={workspace.reports} start={start} busy={busy} onHistory={()=>navigate("Analysis History")} openReport={openReport} openCognitive={openCognitive} onReportIntent={prefetchAnalysisReport}/>,
    "Multimodal analysis":<Multimodal key={id || "new"} id={id} autoStartRequest={autoAnalysisRequest?.id===id ? autoAnalysisRequest : null} onAutoStartHandled={()=>setAutoAnalysisRequest(null)} job={multimodalJobs.jobs[id]} jobError={multimodalJobs.errors[id]}
      onCreate={()=>createAnalysis("multimodal")} initialCollection={initialCollection} onActivate={(sessionId,collection)=>{navigate("Multimodal analysis",sessionId,true);setInitialCollection(collection);}}
      autoReportEmail={autoReportEmail} onRecordingSaved={mergeRecording} onLiveStage={updateLiveStage} onSessionChanged={refreshSession} onTasks={sessionId=>navigate("Multimodal tasks",sessionId)}
      onHistory={()=>navigate("Analysis History")} onStartNew={()=>start("multimodal")} onOpenReport={openReport} onJob={multimodalJobs.watch}/>,
    "Cognitive assessment":<AttenDxFocus autoReportEmail={autoReportEmail} onCreate={(age,permission)=>createAnalysis("cognitive",true,age,permission)}
      onActivityChange={setTaskActive} onSaved={refreshSession}
      onResumeLinked={sessionId=>navigate("Multimodal tasks",sessionId)}/>,
    Consent:!active || active.analysis_type==="multimodal" ? missing : active.consent_status!=="pending" ? <section className="ad-work-entry"><h2>{hasConsent?"Consent recorded":"Participation declined"}</h2>
      <StartButton onClick={()=>hasConsent?resume(active):navigate("Overview")}>{hasConsent?"Continue":"Back to Overview"}</StartButton></section>
      : <div className="ad-consent-entry"><p className="ad-work-kicker">{id}</p><ConsentForm key={id} analysisType={active.analysis_type} onAccept={saveConsent} onDecline={saveConsent} onCancel={()=>navigate("Overview")} busy={busy}/></div>,
    "Research Brief":<EvidenceBrief embedded onBack={()=>navigate("Overview")}/>,
    "Help & guidance":<Help/>,
    "Analysis History":<Reports reports={workspace.reports} cognitiveSessions={cognitiveSessions} onOpenCognitive={openCognitive} onOpenReport={openReport} onCognitiveEmailRetried={refreshSession} onSessionExpired={onSessionExpired}/>,
    "Cognitive report":<SavedCognitiveReport key={`${id}:${attemptId}`} sessionId={id} attemptId={attemptId} onSessionExpired={onSessionExpired} onBack={()=>navigate("Analysis History")}/>,
    "Report PDF":<ReportPdfLink key={`${kind}:${id}:${attemptId}`} kind={kind} id={id} attemptId={attemptId} onSessionExpired={onSessionExpired}
      onView={()=>navigate(kind==="multimodal"?"Analysis":"Cognitive report",id,false,attemptId)} onBack={()=>navigate("Analysis History")}/>,
    "Report link unavailable":<section className="ad-work-entry"><h2>Report link unavailable</h2><p>Open the report from Analysis History.</p><StartButton onClick={()=>navigate("Analysis History")}>Analysis History</StartButton></section>,
    Analysis:<Analysis key={id} reportId={id} onReportLoaded={setLoadedReport} onSessionExpired={onSessionExpired} onOpenSession={()=>navigate("Overview")} onBack={()=>navigate("Analysis History")}/>,
    "Analysis progress":<div className="flow-dashboard"><section className="flow-panel flow-process"><Layers size={30}/><h2>{analysisStatusLabel(job)||"Preparing your report"}</h2><p role="status">{pollError || job?.error || "You can close this page. Your report will appear in Analysis History when it is ready."}</p><button className="secondary-button" onClick={()=>navigate("Overview")}>Return to Overview</button></section></div>
  };
  const reportDestination = ["Cognitive report", "Report PDF", "Report link unavailable"].includes(page);
  const navPage=reportDestination ? "Analysis History" : page==="Multimodal tasks" || (page==="Consent" && active?.analysis_type==="multimodal")
    ? "Multimodal analysis" : page==="Tasks" || (page==="Consent" && active?.analysis_type==="cognitive") ? "Cognitive assessment" : page;
  const toggleMenu=()=>{
    if(mobile){setMenu(!menu);return;}
    setCollapsed(!collapsed);localStorage.setItem("attendx-sidebar-collapsed",String(!collapsed));
  };
  const notice = !focusMode && multimodalJobs.notices.find(job => page!=="Multimodal analysis" || id!==job.session_id);
  return <div className={`attendx-workspace ${focusMode?"ad-focus-mode":""} ${collapsed?"attendx-nav-collapsed":""}`}>
    {!focusMode && <WorkspaceSidebar page={navPage} go={chooseWorkspacePage} onIntent={pageIntent} open={menu} collapsed={collapsed}/>}
    {!focusMode && menu && <button className="attendx-nav-backdrop" aria-label="Close main menu" onClick={()=>setMenu(false)}/>}
    <main className="attendx-workspace-main">
      {!focusMode && <WorkspaceTopbar page={isTaskPage ? "Cognitive assessment" : page} name={user.name} toggle={toggleMenu} expanded={mobile?menu:!collapsed}
        onSettings={()=>navigate("Account settings")} onSignOut={onSignOut}/>}
      <div className="ad-work-content" ref={contentArea}>
      {reportError && ["Overview","Analysis History"].includes(page) && <div className="workspace-error" role="alert">
        Could not refresh recent reports. {reportError}<button type="button" className="text-button" onClick={refreshReports}>Retry</button>
      </div>}
      {error && <div role="alert" className="workspace-error">{error}<button className="text-button" onClick={()=>setError("")}>Dismiss</button></div>}
      {busy && !focusMode && <p className="ad-work-status" role="status">Working…</p>}
      <Suspense fallback={<p className="ad-work-status" role="status">Loading {page.toLowerCase()}…</p>}>{isTaskPage ? (hasConsent && (page==="Multimodal tasks" ? canRunLinkedTask : active.analysis_type!=="multimodal")
        ? <AttenDxFocus key={id} parent={active} linked={page==="Multimodal tasks"}
            onCreate={(age,permission)=>createAnalysis("cognitive",true,age,permission)} onActivityChange={setTaskActive} onSaved={sessionId=>{void refreshSession(sessionId);if(page==="Multimodal tasks"){invalidateMultimodal(sessionId);void getMultimodal(sessionId).catch(()=>{});}}}
            onDone={result=>{
              if (page==="Multimodal tasks" && result?.autoStart===true) setAutoAnalysisRequest({id});
              else setAutoAnalysisRequest(null);
              navigate(page==="Multimodal tasks"?"Multimodal analysis":"Cognitive assessment",page==="Multimodal tasks"?id:null);
            }}/>
        : missing) : pages[page] || pages.Overview}</Suspense>
      </div>
    </main>
    {notice && <aside className="amfn-notification" role="status">
      <div><strong>Your report is ready.</strong><p>Your multimodal analysis is complete.</p>
        <a className="amfn-link" href={reportHref(notice.report_id)}
          onClick={event=>{multimodalJobs.dismiss(notice.job_id);if(!event.ctrlKey&&!event.metaKey&&!event.shiftKey&&!event.altKey&&event.button===0){event.preventDefault();openReport(notice.report_id);}}}>View report <ArrowUpRight size={14} aria-hidden="true"/></a></div>
      <button type="button" aria-label="Dismiss report notification" onClick={()=>multimodalJobs.dismiss(notice.job_id)}><X size={16} aria-hidden="true"/></button>
    </aside>}
    <Suspense fallback={null}><WorkspaceAmoeba hidden={focusMode} route={reportDestination ? "Analysis History" : page} analysisId={reportDestination?null:id} liveStage={amoebaStage} currentReport={page==="Analysis" && (loadedReport?.report_id||loadedReport?.id)===id?loadedReport.report:null} token={account.token} sessionKey={amoebaSessionKey(account.token)}/></Suspense>
    {tourActive && !focusMode && <WorkspaceTour page={page} navigate={navigate} onFinish={finishTour}/>}
  </div>;
}

export default function App() {
  const [brief, setBrief] = useState(() => new URLSearchParams(window.location.search).has("research-brief"));
  function openBrief(show) {
    const url = new URL(window.location.href);
    if (show) url.searchParams.set("research-brief", "");
    else {
      url.searchParams.delete("research-brief");
      url.hash = "";
    }
    window.history.pushState({}, "", url);
    setBrief(show);
    window.scrollTo(0, 0);
  }
  useEffect(() => {
    const syncBrief = () => setBrief(new URLSearchParams(window.location.search).has("research-brief"));
    window.addEventListener("popstate", syncBrief);
    return () => window.removeEventListener("popstate", syncBrief);
  }, []);
  const [user,setUser]=useState(null);
  const [authLoading,setAuthLoading]=useState(true);
  const [authError,setAuthError]=useState("");
  const [attempt,setAttempt]=useState(0);
  useEffect(()=>{
    let active=true;
    async function restore(){
      setAuthError("");setAuthLoading(true);
      try{
        const token=localStorage.getItem("attendx-auth-token");
        if(!token){clearAmoebaWindow();return;}
        const response=await fetch(pilotAuthUrl("/api/auth/session"),{headers:{Authorization:`Bearer ${token}`}});
        if(!active)return;
        if(response.status===401){localStorage.removeItem("attendx-auth-token");clearAmoebaWindow();return;}
        if(!response.ok)throw Error();
        const account=await response.json();
        if(active){clearSignupDraft();localStorage.setItem("attendx-auth-token",account.token);setUser(account);}
      }catch{if(active)setAuthError("Couldn’t reconnect to your account.");}
      finally{if(active)setAuthLoading(false);}
    }
    restore();return ()=>{active=false;};
  },[attempt]);
  function clearSession(preserveReport = false){
    clearSignupDraft();
    clearAmoebaWindow();
    localStorage.removeItem("attendx-auth-token");setAuthError("");setUser(null);setBrief(false);
    if (!preserveReport || !preserveAssessmentOnSignIn(window.location.search)) window.history.replaceState({},"",window.location.pathname);
  }
  useEffect(() => {
    if (!user?.token) return;
    const token = user.token;
    let lastCheck = Date.now();
    let checking = false;
    async function checkSession() {
      if (document.hidden || checking || Date.now() - lastCheck < 15000) return;
      checking = true;
      lastCheck = Date.now();
      try {
        const response = await fetch(pilotAuthUrl("/api/auth/session"), {
          headers:{Authorization:`Bearer ${token}`}, signal: AbortSignal.timeout(15000),
        });
        if (response.status === 401 && localStorage.getItem("attendx-auth-token") === token) clearSession(true);
      } catch { /* Protected APIs still enforce access when the server reconnects. */ }
      finally { checking = false; }
    }
    function syncSession(event) {
      if (event.key !== "attendx-auth-token") return;
      if (!event.newValue) clearSession();
      else if (amoebaSessionKey(event.newValue) !== amoebaSessionKey(token)) {
        clearAmoebaWindow();
        setUser(null);
        setAuthLoading(true);
        setAttempt(current => current + 1);
      } else if (event.newValue !== token) {
        setUser(current => current ? { ...current, token: event.newValue } : current);
      }
    }
    const timer = window.setInterval(checkSession, 60000);
    window.addEventListener("focus", checkSession);
    window.addEventListener("storage", syncSession);
    return () => {
      window.clearInterval(timer);
      window.removeEventListener("focus", checkSession);
      window.removeEventListener("storage", syncSession);
    };
  }, [user?.token]);
  function signOut(preserveReport = false){
    const token = localStorage.getItem("attendx-auth-token");
    clearSession(preserveReport);
    if (token) fetch(pilotAuthUrl("/api/auth/signout"), {method:"POST", headers:{Authorization:`Bearer ${token}`}, keepalive:true}).catch(() => {});
  }
  if(brief && !user) return <Suspense fallback={<WorkspaceLoading/>}><EvidenceBrief onBack={()=>openBrief(false)}/></Suspense>;
  if(authLoading)return <main className="session-checking" role="status">Restoring your account…</main>;
  if(authError)return <main className="session-checking"><p role="alert">{authError}</p><button className="primary-button" onClick={()=>setAttempt(n=>n+1)}>Retry</button><button className="text-button" onClick={()=>signOut(true)}>Sign in instead</button></main>;
  if(user)return <SignedIn key={amoebaSessionKey(user.token) || user.userId} account={user} onSignOut={()=>signOut()} onSessionExpired={()=>{if (localStorage.getItem("attendx-auth-token") === user.token) clearSession(true);}}/>;
  return <Login onResearch={()=>openBrief(true)} onLogin={account=>{clearAmoebaWindow();localStorage.setItem("attendx-auth-token",account.token);setUser(account);}}/>;
}

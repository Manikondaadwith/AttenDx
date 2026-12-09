import { useCallback, useEffect, useRef, useState } from "react";
import { reportDeliveryInProgress } from "./reportDeliveryState.js";
import { getAnalysisJob } from "./participantRepository.js";

const needsPolling = job => ["queued","running"].includes(job.status)
  || job.status === "completed" && reportDeliveryInProgress(job);

export function useMultimodalJobs(sessionKey, sessions, onReport, visibleSession) {
  const [jobs, setJobs] = useState({});
  const [errors, setErrors] = useState({});
  const [notices, setNotices] = useState([]);
  const storeKey = sessionKey && `attendx-multimodal-jobs:${sessionKey}`;
  const tracked = useRef(null);
  if (!tracked.current) {
    try { tracked.current = JSON.parse(sessionStorage.getItem(storeKey)) || {}; }
    catch { tracked.current = {}; }
  }
  const currentSession = useRef(visibleSession);
  currentSession.current = visibleSession;
  const refreshReports = useRef(onReport);
  refreshReports.current = onReport;

  const watch = useCallback(job => {
    if (job?.kind !== "multimodal") return;
    const prior = tracked.current[job.job_id];
    if (job.status === "completed" && job.report_id && prior === "watch") {
      tracked.current[job.job_id]="seen";
      if (currentSession.current !== job.session_id) setNotices(current=>[...current, job]);
      refreshReports.current();
    } else if (["queued","running"].includes(job.status) && !prior) {
      tracked.current[job.job_id]="watch";
    }
    if (storeKey) try { sessionStorage.setItem(storeKey,JSON.stringify(tracked.current)); } catch { /* Optional tab storage. */ }
    setJobs(current=>{
      const previous=current[job.session_id];
      if (previous?.job_id === job.job_id && (previous.status==="completed" && job.status!=="completed"
        || Object.keys(job).every(key=>job[key]===previous[key]))) return current;
      return {...current,[job.session_id]:job};
    });
  },[storeKey]);

  useEffect(() => {
    sessions?.forEach(session=>watch(session.analysis_job));
  },[sessions,watch]);

  const polling = Object.values(jobs).filter(needsPolling).map(job=>job.job_id).sort().join(",");
  useEffect(() => {
    if (!polling) return;
    let current=true;
    let timer;
    let running = false;
    let failures = 0;
    async function poll() {
      if (!current || document.hidden || running) return;
      running = true;
      const outcomes = await Promise.all(polling.split(",").map(async jobId=>{
        try {
          const job=await getAnalysisJob(jobId);
          if (!current) return;
          watch(job);
          setErrors(errors=>errors[job.session_id] ? {...errors,[job.session_id]:""} : errors);
          return true;
        } catch (reason) {
          if (!current) return;
          const item=Object.values(jobs).find(job=>job.job_id===jobId);
          if (item) setErrors(errors=>({...errors,[item.session_id]:reason.message}));
          return false;
        }
      }));
      running = false;
      failures = outcomes.some(result => result === false) ? Math.min(failures + 1, 3) : 0;
      if (current && !document.hidden) timer=setTimeout(poll,3000 * 2 ** failures);
    }
    function visibilityChanged() {
      clearTimeout(timer);
      if (!document.hidden) void poll();
    }
    void poll();
    document.addEventListener("visibilitychange", visibilityChanged);
    return () => {
      current=false;
      clearTimeout(timer);
      document.removeEventListener("visibilitychange", visibilityChanged);
    };
  },[polling,watch]);

  return {jobs, errors, notices, watch, dismiss:id=>setNotices(current=>current.filter(job=>job.job_id!==id))};
}

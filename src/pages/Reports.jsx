import { Download, FileText, Search } from "lucide-react";
import { useMemo, useState } from "react";
import { downloadCognitiveReport, prefetchAnalysisReport } from "../services/participantRepository.js";
import { retryCognitiveEmail } from "../services/participantRepository.js";
import Analysis, { downloadSavedReport, emailStatusLabel } from "./Analysis.jsx";

export default function Reports({ reports = [], cognitiveSessions = [], onOpenReport, onOpenCognitive, onCognitiveEmailRetried }) {
  const [query, setQuery] = useState("");
  const [fromDate, setFromDate] = useState("");
  const [toDate, setToDate] = useState("");
  const [selected, setSelected] = useState(null);
  const [downloading, setDownloading] = useState(null);
  const [downloadError, setDownloadError] = useState("");
  const completed = useMemo(() => reports.filter((item) => item.analysis_report === true && item.status === "completed"), [reports]);
  const filtered = useMemo(() => completed.filter((item) => {
    const time = new Date(item.created_at);
    const date = [time.getFullYear(), String(time.getMonth()+1).padStart(2, "0"), String(time.getDate()).padStart(2, "0")].join("-");
    return (!query || [item.participant_id, item.assessment_id].join(" ").toLowerCase().includes(query.toLowerCase())) && (!fromDate || date >= fromDate) && (!toDate || date <= toDate);
  }), [completed, query, fromDate, toDate]);
  async function downloadReport(item) {
    if (downloading) return;
    setDownloading(item.report_id || item.id);
    setDownloadError("");
    try { await downloadSavedReport(item); }
    catch (error) { setDownloadError(error.message || "Could not download this report."); }
    finally { setDownloading(null); }
  }
  async function downloadCognitive(id) {
    if (downloading) return;
    setDownloading(id);setDownloadError("");
    try {await downloadCognitiveReport(id);}
    catch (error) {setDownloadError(error.message);}
    finally {setDownloading(null);}
  }
  const [retryingEmail, setRetryingEmail] = useState(null);
  async function retryEmail(id) {
    if (retryingEmail) return;
    setRetryingEmail(id);
    setDownloadError("");
    try {
      await retryCognitiveEmail(id);
      await onCognitiveEmailRetried?.(id);
    } catch (error) { setDownloadError(error.message); }
    finally { setRetryingEmail(null); }
  }
  if (selected) return <Analysis reportId={selected.report_id || selected.id} onBack={() => setSelected(null)} />;
  const openReport = (item) => onOpenReport ? onOpenReport(item.report_id || item.id) : setSelected(item);
  return <div className="page-content history-page rv-history"><header className="history-heading"><div><h2>Saved reports</h2><p>Reopen a session report or download its PDF.</p></div><span className="history-count">{filtered.length} {filtered.length === 1 ? "report" : "reports"}</span></header>
    <div className="history-filters"><label><Search size={15}/><input type="search" aria-label="Search by Analysis ID" value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Analysis ID"/></label><label>From<input type="date" value={fromDate} max={toDate || undefined} onChange={(event) => setFromDate(event.target.value)}/></label><label>To<input type="date" min={fromDate || undefined} value={toDate} onChange={(event) => setToDate(event.target.value)}/></label></div>
    {downloadError && <p className="upload-error" role="alert">{downloadError}</p>}
    {filtered.length ? <div className="history-table-wrap"><table className="analysis-history-table"><thead><tr><th scope="col">Analysis ID</th><th scope="col">Report created</th><th scope="col">Email</th><th scope="col">Actions</th></tr></thead><tbody>{filtered.map((item) => <tr key={item.report_id || item.id}><td><strong>{item.assessment_id}</strong></td><td>{new Date(item.created_at).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" })}</td><td>{emailStatusLabel(item.email_status) || "—"}</td><td><div className="analysis-history-actions"><button className="text-button" onPointerEnter={()=>prefetchAnalysisReport(item.report_id||item.id)} onFocus={()=>prefetchAnalysisReport(item.report_id||item.id)} onClick={() => openReport(item)}>View report</button>{item.pdf_available !== false && <button className="text-button" onClick={() => downloadReport(item)} disabled={Boolean(downloading)}><Download size={14}/>{downloading === (item.report_id || item.id) ? "Preparing…" : "PDF"}</button>}</div></td></tr>)}</tbody></table></div> : <section className="history-empty"><FileText size={25}/><h3>{completed.length ? "No matching reports" : cognitiveSessions.length ? "No multimodal reports yet" : "Your reports will appear here"}</h3><p>{completed.length ? "Try a different ID or date range." : "Attach both recordings and complete the exploratory tasks to prepare a descriptive report."}</p></section>}
    {!!cognitiveSessions.length && <section className="ad-history-cognitive">
      <h3>Cognitive assessments</h3>
      <ul>{cognitiveSessions.map(item=><li key={item.session_id}>
        <div><strong>{item.session_id}</strong><p>{item.behavioral.completed_at ? new Date(item.behavioral.completed_at).toLocaleDateString() : "Completion date unavailable"} · Descriptive results{item.analysis_job?.kind==="cognitive_mail" ? ` · ${emailStatusLabel(item.analysis_job.email_status)||"Email pending"}` : ""}</p></div>
        {item.analysis_job?.kind === "cognitive_mail" && item.analysis_job.email_status === "failed" &&
          <button className="text-button" disabled={Boolean(retryingEmail)} onClick={()=>retryEmail(item.session_id)}>Retry email</button>}
        <button className="text-button" onClick={()=>onOpenCognitive(item.session_id)}>View report</button>
        <button className="text-button" disabled={Boolean(downloading)} onClick={()=>downloadCognitive(item.session_id)}><Download size={14}/> PDF</button>
      </li>)}</ul>
    </section>}
  </div>;
}

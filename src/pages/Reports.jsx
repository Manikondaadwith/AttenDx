import { Download, FileText, Search } from "lucide-react";
import { useMemo, useState } from "react";
import { prefetchAnalysisReport } from "../services/participantRepository.js";
import { useReportDownload } from "../services/useReportDownload.js";
import { retryCognitiveEmail } from "../services/participantRepository.js";
import Analysis from "./Analysis.jsx";
import { reportDocumentLabel, reportEmailLabel } from "../services/reportDeliveryState.js";

export default function Reports({ reports = [], cognitiveSessions = [], onOpenReport, onOpenCognitive, onCognitiveEmailRetried, onSessionExpired }) {
  const [query, setQuery] = useState("");
  const [fromDate, setFromDate] = useState("");
  const [toDate, setToDate] = useState("");
  const [selected, setSelected] = useState(null);
  const documents = useReportDownload(selected?.id || "history", onSessionExpired);
  const [emailError, setEmailError] = useState("");
  const documentButton = (kind, id, label, attemptId, status) => {
    const preparing = documents.pending?.kind === kind && documents.pending?.id === id;
    return <button type="button" className="text-button" title={status === "preparable" ? `${label}: will be prepared on request` : label}
      onClick={() => documents.download(kind, id, attemptId)} disabled={Boolean(documents.pending)} aria-busy={preparing}>
      <Download size={14} aria-hidden="true"/>{preparing ? "Preparing…" : label}
    </button>;
  };
  const completed = useMemo(() => reports.filter((item) => item.analysis_report === true && item.status === "completed"), [reports]);
  const filtered = useMemo(() => completed.filter((item) => {
    const time = new Date(item.created_at);
    const date = [time.getFullYear(), String(time.getMonth()+1).padStart(2, "0"), String(time.getDate()).padStart(2, "0")].join("-");
    return (!query || [item.participant_id, item.assessment_id].join(" ").toLowerCase().includes(query.toLowerCase())) && (!fromDate || date >= fromDate) && (!toDate || date <= toDate);
  }), [completed, query, fromDate, toDate]);
  const [retryingEmail, setRetryingEmail] = useState(null);
  async function retryEmail(id) {
    if (retryingEmail) return;
    setRetryingEmail(id);
    setEmailError("");
    try {
      await retryCognitiveEmail(id);
      await onCognitiveEmailRetried?.(id);
    } catch (error) { setEmailError(error.message); }
    finally { setRetryingEmail(null); }
  }
  if (selected) return <Analysis reportId={selected.report_id || selected.id} onBack={() => setSelected(null)} onSessionExpired={onSessionExpired}/>;
  const openReport = (item) => onOpenReport ? onOpenReport(item.report_id || item.id) : setSelected(item);
  return <div className="page-content history-page rv-history"><header className="history-heading"><div><h2>Saved reports</h2><p>Reopen a saved report or download its documents.</p></div><span className="history-count">{filtered.length} {filtered.length === 1 ? "report" : "reports"}</span></header>
    <div className="history-filters"><label><Search size={15}/><input type="search" aria-label="Search by Analysis ID" value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Analysis ID"/></label><label>From<input type="date" value={fromDate} max={toDate || undefined} onChange={(event) => setFromDate(event.target.value)}/></label><label>To<input type="date" min={fromDate || undefined} value={toDate} onChange={(event) => setToDate(event.target.value)}/></label></div>
    {(documents.error || emailError) && <p className="upload-error" role="alert">{documents.error || emailError}</p>}
    <section aria-label="Multimodal analyses">
      <h3>Multimodal analyses</h3>
      {filtered.length ? <div className="history-table-wrap"><table className="analysis-history-table" role="table" aria-label="Saved multimodal reports">
        <thead role="rowgroup"><tr role="row"><th role="columnheader" scope="col">Analysis ID</th><th role="columnheader" scope="col">Report created</th><th role="columnheader" scope="col">Email</th><th role="columnheader" scope="col">Actions</th></tr></thead>
        <tbody role="rowgroup">{filtered.map(item => {
          const id = item.report_id || item.id;
          return <tr role="row" key={id}><td role="cell" className="analysis-history-id"><strong>{item.assessment_id}</strong></td>
            <td role="cell" className="analysis-history-date">{new Date(item.created_at).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" })}</td>
            <td role="cell" className="analysis-history-email">{reportEmailLabel(item) || "—"}</td>
            <td role="cell" className="analysis-history-documents">{reportDocumentLabel(item) && <small>{reportDocumentLabel(item)}</small>}<div className="analysis-history-actions">
              <button type="button" className="text-button" onPointerEnter={() => prefetchAnalysisReport(id)}
                onFocus={() => prefetchAnalysisReport(id)} onClick={() => openReport(item)}>View report</button>
              {item.pdf_available !== false ? documentButton("multimodal", id, "Multimodal PDF", null, item.combined_pdf_status) : <small>Multimodal PDF unavailable</small>}
              {item.cognitive_pdf_available === true ? documentButton("associated-cognitive", id, "Cognitive PDF", null, item.cognitive_pdf_status) : <small>Cognitive PDF unavailable</small>}
            </div></td></tr>;
        })}</tbody>
      </table></div> : <section className="history-empty"><FileText size={25}/><h3>{completed.length ? "No matching reports" : cognitiveSessions.length ? "No multimodal reports yet" : "Your reports will appear here"}</h3>
        <p>{completed.length ? "Try a different ID or date range." : "Attach both recordings and complete the exploratory tasks to prepare a descriptive report."}</p></section>}
    </section>
    {!!cognitiveSessions.length && <section className="ad-history-cognitive">
      <h3>Cognitive assessments</h3>
      <ul>{cognitiveSessions.map(item=><li key={item.session_id}>
        <div><strong>{item.session_id}</strong><p>{item.behavioral.completed_at ? new Date(item.behavioral.completed_at).toLocaleDateString() : "Completion date unavailable"} · Descriptive results{item.analysis_job?.kind==="cognitive_mail" && reportEmailLabel(item.analysis_job,"cognitive") ? ` · ${reportEmailLabel(item.analysis_job,"cognitive")}` : ""}{item.analysis_job?.kind==="cognitive_mail" && reportDocumentLabel(item.analysis_job) ? ` · ${reportDocumentLabel(item.analysis_job)}` : ""}</p></div>
        {item.analysis_job?.kind === "cognitive_mail" && item.analysis_job.email_status === "failed" &&
          <button className="text-button" disabled={Boolean(retryingEmail)} onClick={()=>retryEmail(item.session_id)}>Retry email</button>}
        <button className="text-button" onClick={()=>onOpenCognitive?.(item.session_id, item.behavioral.attempt_id)}>View report</button>
        {documentButton("cognitive", item.session_id, "Cognitive PDF", item.behavioral.attempt_id)}
      </li>)}</ul>
    </section>}
  </div>;
}

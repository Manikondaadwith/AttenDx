import { useEffect, useRef, useState } from "react";
import { getLinkedReportPdf, reportPdfName } from "../services/reportLinks.js";

export default function ReportPdfLink({ kind, id, attemptId, onView, onBack, onSessionExpired }) {
  const [attempt, setAttempt] = useState(0);
  const [url, setUrl] = useState("");
  const [error, setError] = useState("");
  const download = useRef(null);
  const expired = useRef(onSessionExpired);
  expired.current = onSessionExpired;
  useEffect(() => {
    const controller = new AbortController();
    let objectUrl;
    const timer = setTimeout(() => controller.abort(new DOMException("Preparing the PDF took too long. Try again.", "TimeoutError")), 90_000);
    setUrl(""); setError("");
    getLinkedReportPdf(kind, id, controller.signal, attemptId)
      .then(pdf => {
        if (controller.signal.aborted) return;
        objectUrl = URL.createObjectURL(pdf);
        setUrl(objectUrl);
      })
      .catch(reason => {
        if (controller.signal.aborted && controller.signal.reason?.name === "TimeoutError") {
          setError("Preparing the PDF took too long. Try again."); return;
        }
        if (controller.signal.aborted) return;
        if (reason.name === "AbortError") { setError("Your session changed. Try the download again."); return; }
        if (reason.status === 401) return expired.current?.();
        setError(reason.name === "TimeoutError" ? "Preparing the PDF took too long. Try again." : reason.message);
      }).finally(() => clearTimeout(timer));
    return () => {
      clearTimeout(timer);
      controller.abort();
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [kind, id, attemptId, attempt]);

  useEffect(() => {
    if (url) download.current?.click();
  }, [url]);

  return <section className="ad-work-entry">
    <h2>Download assessment PDF</h2>
    {error ? <p role="alert">{error}</p>
      : url ? <p role="status">Your PDF is ready. If it didn’t download automatically, use the link below.</p>
      : <p role="status">Preparing your saved report…</p>}
    {url && <p><a className="primary-button" ref={download} href={url} download={reportPdfName(kind, id)}>Download PDF</a></p>}
    {error && <button className="primary-button" type="button" onClick={() => setAttempt(n => n+1)}>Retry download</button>}
    <button type="button" className="text-button" onClick={onView}>View report</button>
    <button type="button" className="text-button" onClick={onBack}>Analysis History</button>
  </section>;
}

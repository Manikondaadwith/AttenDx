import { useEffect, useRef, useState } from "react";
import { getLinkedReportPdf, reportPdfName } from "./reportLinks.js";

export async function downloadReportDocument(kind, id, signal, attemptId) {
  const blob = await getLinkedReportPdf(kind, id, signal, attemptId);
  if (signal?.aborted) return;
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = reportPdfName(kind, id);
  document.body.append(anchor);
  anchor.click();
  anchor.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 30_000);
}

export function useReportDownload(scope, onSessionExpired) {
  const operation = useRef(null);
  const [pending, setPending] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => {
    setPending(null);
    setError("");
    return () => {
      operation.current?.abort();
      operation.current = null;
    };
  }, [scope]);

  async function download(kind, id, attemptId) {
    if (!id || operation.current) return;
    const request = new AbortController();
    operation.current = request;
    setPending({ kind, id });
    setError("");
    try {
      await downloadReportDocument(kind, id, AbortSignal.any([request.signal, AbortSignal.timeout(65000)]), attemptId);
    } catch (reason) {
      if (!request.signal.aborted && reason.name !== "AbortError") {
        if (reason.status === 401 && onSessionExpired) onSessionExpired();
        else setError(reason.name === "TimeoutError" ? "The PDF took too long to prepare. Try again." : reason.message || "Could not download this PDF.");
      }
    } finally {
      if (operation.current === request) {
        operation.current = null;
        setPending(null);
      }
    }
  }

  return { pending, error, download };
}

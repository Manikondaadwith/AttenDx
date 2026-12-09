import { Mail } from "lucide-react";
import { reportDocumentLabel, reportEmailLabel } from "../services/reportDeliveryState.js";

export default function ReportDeliveryNote({ item, kind, onRetry, busy }) {
  const document = reportDocumentLabel(item);
  const email = reportEmailLabel(item, kind);
  if (!document && !email) return null;
  return <div className="report-delivery-note" role="status">
    {document && <span>{document}.</span>}
    {email && <span><Mail size={15} aria-hidden="true"/> {email}{email.endsWith(".") ? "" : "."}</span>}
    {item.email_status === "failed" && onRetry && <button className="amfn-link" type="button" disabled={busy} onClick={onRetry}>Retry email</button>}
  </div>;
}

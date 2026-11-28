import { useEffect, useRef, useState } from "react";
import { EEGTimeline, MRIIntensityViews } from "../pages/Analysis.jsx";
import { getRecordingPreview } from "../services/participantRepository.js";

export default function RecordingPreview({ asset, sessionId }) {
  const [preview, setPreview] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const activeRequest = useRef(null);
  useEffect(() => () => activeRequest.current?.abort(), []);

  async function showPreview() {
    const request = new AbortController();
    activeRequest.current = request;
    setLoading(true);
    setError("");
    try {
      setPreview(await getRecordingPreview(sessionId, asset.asset_id, request.signal));
    } catch (reason) {
      if (!request.signal.aborted) setError(reason.message);
    } finally {
      if (!request.signal.aborted) setLoading(false);
    }
  }

  if (preview) return <div className="ev-recording-preview">{asset.modality === "eeg"
    ? <EEGTimeline trace={preview.timeline}/>
    : <MRIIntensityViews preview={preview.intensity_preview}/>}</div>;
  return <div className="ev-recording-preview">
    {error && <p role="alert">{error}</p>}
    <button className="secondary-button" type="button" disabled={loading} onClick={showPreview}>
      {loading ? "Opening preview…" : error ? "Retry preview" : "Preview recording"}
    </button>
  </div>;
}

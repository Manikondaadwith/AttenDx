import { useEffect, useRef, useState } from "react";
import { CloudUpload, File, X } from "lucide-react";
import { uploadResearchFileWithProgress } from "../api.js";

export default function UploadPage({ modality, assessmentSessionId, onUploaded }) {
  const [file, setFile] = useState(null);
  const [progress, setProgress] = useState(null);
  const [error, setError] = useState("");
  const request = useRef(null);
  const input = useRef(null);
  useEffect(() => () => request.current?.abort(), []);
  const isEEG = modality === "eeg";
  const choose = (next) => {
    if (!next || request.current) return;
    setError("");
    if (!next.size || next.size > 200 * 1024 * 1024) {
      setFile(null);
      setError(next.size ? "Choose a file smaller than 200 MB." : "This file is empty. Choose another file.");
      return;
    }
    setFile(next);
  };
  async function submit(event) {
    event.preventDefault();
    if (!file || request.current) return;
    setProgress(0);
    setError("");
    try {
      request.current = uploadResearchFileWithProgress(modality, file, assessmentSessionId, setProgress);
      const asset = await request.current.promise;
      onUploaded(asset);
      setFile(null);
      if (input.current) input.current.value = "";
    } catch (reason) {
      if (reason.name !== "AbortError") setError(reason.message || "Upload failed. Please try again.");
    } finally {
      request.current = null;
      setProgress(null);
    }
  }
  return <form className="flow-upload" onSubmit={submit}>
    <label className="flow-drop" onDragOver={e=>e.preventDefault()} onDrop={e=>{e.preventDefault();choose(e.dataTransfer.files?.[0]);}}>
      <input ref={input} type="file" aria-label={isEEG ? "Select EEG recording" : "Select MRI scan"} disabled={progress !== null} onChange={e=>choose(e.target.files?.[0])}/>
      <CloudUpload size={29}/><strong>{isEEG ? "Choose your EEG recording" : "Choose your MRI scan"}</strong>
      <span>Drop a file here or browse</span><small>{isEEG ? "Resting-state EEG · EDF, BDF, SET or MAT" : "T1-weighted MRI · NIfTI (.nii or .nii.gz)"} · Up to 200 MB</small>
    </label>
    {file && <div className="flow-file"><File size={18}/><span>{file.name} <small>{Math.max(1,Math.round(file.size / 1024))} KB</small></span>{progress === null && <button className="icon-button" type="button" aria-label="Remove file" onClick={()=>{setFile(null);input.current.value="";}}><X size={16}/></button>}</div>}
    {progress !== null && <div role="status"><progress max={100} value={progress}/> {progress < 100 ? `Uploading · ${progress}%` : "Checking file…"}</div>}
    {error && <p role="alert" className="upload-error">{error}</p>}
    <div className="flow-actions"><button className="primary-button" disabled={!file || progress !== null}>Upload and check {isEEG ? "EEG" : "MRI"}</button>{progress !== null && <button type="button" className="text-button" onClick={()=>request.current?.abort()}>Cancel</button>}</div>
  </form>;
}

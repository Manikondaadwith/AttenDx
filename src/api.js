import { usesVercelGateway } from "./services/apiUrl.js";

// Use the Vite /api proxy by default. This keeps API and upload requests on
// the page's origin and avoids bypassing the configured backend port.
const API_BASE = import.meta.env?.VITE_API_URL || "";

export async function checkBackend() {
  const response = await fetch(`${API_BASE}/api/health`);

  if (!response.ok) {
    throw new Error("Backend connection failed");
  }

  return response.json();
}


// XMLHttpRequest is used for upload progress and cancellation. The backend
// returns upload and structural-check metadata. Scientific QC is separate.
export function uploadResearchFileWithProgress(modality, file, sessionId, onProgress, { previewOnly = false, companions = [] } = {}) {
  if (usesVercelGateway) return uploadVercelRecording(modality, file, sessionId, onProgress, { previewOnly, companions });
  const xhr = new XMLHttpRequest();
  const formData = new FormData();
  formData.append("file", file);
  for (const companion of companions) formData.append("companions",companion);
  const token = localStorage.getItem("attendx-auth-token");
  const promise = new Promise((resolve, reject) => {
    xhr.open("POST", `${API_BASE}/api/uploads/${modality}?session_id=${encodeURIComponent(sessionId)}`);
    if (token) xhr.setRequestHeader("Authorization", `Bearer ${token}`);
    if (previewOnly) xhr.setRequestHeader("X-AttenDx-Preview-Only", "true");
    xhr.upload.onprogress = (event) => {
      if (event.lengthComputable) onProgress(Math.round((event.loaded / event.total) * 100));
    };
    xhr.onload = () => {
      let data;
      try { data = JSON.parse(xhr.responseText); } catch { data = {}; }
      if (xhr.status >= 200 && xhr.status < 300) resolve(data);
      else reject(new Error(data.detail || "Upload failed. Please try again."));
    };
    xhr.onerror = () => reject(new Error("Could not connect to the upload service."));
    xhr.onabort = () => reject(new DOMException("Upload cancelled", "AbortError"));
    xhr.send(formData);
  });
  return { promise, abort: () => xhr.abort() };
}
export function uploadVercelRecording(modality, file, sessionId, onProgress, { previewOnly = false, companions = [] } = {}) {
  const controller = new AbortController();
  let uploadId = null, finishing = false;
  const endpoint = '/api/recording-uploads';
  async function request(path, method, body, signal = controller.signal) {
    const token = localStorage.getItem('attendx-auth-token');
    if (!token) throw new Error('Sign in to upload recordings.');
    const headers = { Authorization: `Bearer ${token}` };
    const binary=body instanceof Blob;
    if (body !== undefined) headers['Content-Type'] = binary?'application/octet-stream':'application/json';
    const response = await fetch('/api/assessment?route='+encodeURIComponent(endpoint+path), {
      method, headers, body: body===undefined ? undefined : binary ? body : JSON.stringify(body), signal: AbortSignal.any([signal,AbortSignal.timeout(65000)]),
    });
    let data;
    try { data=await response.json(); } catch { throw new Error('Recording service returned an invalid response.'); }
    if (!response.ok) throw Object.assign(new Error(typeof data.detail==='string'?data.detail:'Recording upload failed.'),{status:response.status});
    return data;
  }
  const promise = (async () => {
    if (previewOnly) throw new Error('Use the guided multimodal recording collection.');
    if (!file || !sessionId) throw new Error('Choose an assessment and a recording.');
    const files=[file,...companions], total=files.reduce((s,f)=>s+f.size,0);
    const started=performance.now();
    onProgress?.(0, "starting");
    const binaryRequested=localStorage.getItem("attendx-legacy-recording-upload")!=="1";
    const start=await request('/start','POST',{modality,session_id:sessionId,chunk_bytes:binaryRequested?4194304:3145728,parallel_chunks:true,binary_chunks:binaryRequested,files:files.map(f=>({name:f.name,size:f.size}))});
    if (!/^[0-9a-f]{32}$/.test(start.upload_id)||!(start.binary_chunks===true ? start.chunk_bytes===4194304 && start.parallel_chunks===true : [2097152,3145728].includes(start.chunk_bytes))) throw new Error('Invalid recording upload configuration.');
    uploadId=start.upload_id;
    let sent=0; const transferStarted=performance.now();
    const parts=[];
    for(let i=0;i<files.length;i++) for(let offset=0;offset<files[i].size;offset+=start.chunk_bytes) parts.push({i,offset});
    let cursor=0, failure=null;
    async function sendPart({i,offset}) {
        const blob=files[i].slice(offset,offset+start.chunk_bytes);
        let path='/'+uploadId+'/chunk-binary/'+i+'/'+offset, payload=blob;
        if(start.binary_chunks!==true){
          const bytes=new Uint8Array(await blob.arrayBuffer());
          let encoded='';
          for(let j=0;j<bytes.length;j+=16384) encoded+=String.fromCharCode(...bytes.subarray(j,j+16384));
          payload={file_index:i,offset,data:btoa(encoded)};path='/'+uploadId+'/chunk';
        }
        let ack;
        for(let attempt=0;;attempt++) {
          try { ack=await request(path,'POST',payload);break; }
          catch(error) {
            if(controller.signal.aborted||attempt>=2||(error.status && ![502,503,504].includes(error.status)))throw error;
            await new Promise(resolve=>setTimeout(resolve,1000*(attempt+1)));
          }
        }
        if(start.parallel_chunks ? ack.offset!==offset || ack.length!==blob.size : ack.received!==offset+blob.size)throw new Error('Recording transfer offset mismatch.');
        sent+=blob.size;onProgress?.(Math.round(100*sent/total), "transferring");
    }
    async function lane(){
      while(!failure && cursor<parts.length){
        const part=parts[cursor++];
        try{await sendPart(part);}catch(error){failure ||= error;}
      }
    }
    await Promise.all(Array.from({length:start.parallel_chunks===true?3:1},lane));
    if(failure)throw failure;
    finishing=true;
    const transferMs=performance.now()-transferStarted;
    onProgress?.(100,"checking");
    await request('/'+uploadId+'/finish','POST');
    for(let i=0;i<240;i++) {
      const result=await request('/'+uploadId+'/status','GET');
      if(result.state==='complete'){
        onProgress?.(100,"complete");
        console.info("ATTENDX_UPLOAD_TIMING",{modality,bytes:total,chunkBytes:start.chunk_bytes,transferMs:Math.round(transferMs),totalMs:Math.round(performance.now()-started),parallelLanes:start.parallel_chunks===true?3:1,transport:start.binary_chunks===true?'binary':'base64',serverTimings:result.timings||null});
        return result.result;
      }
      if(result.state==='checking') onProgress?.(100,result.phase||"checking");
      if(result.state==='failed'||result.state==='cancelled')throw new Error(result.detail||'Recording upload did not complete.');
      if(result.state!=='checking')throw new Error('Recording check was interrupted. Refresh the assessment.');
      await new Promise(resolve=>setTimeout(resolve,2000));
      if(controller.signal.aborted)throw new DOMException('Upload cancelled','AbortError');
    }
    throw new Error('Recording check is still running. Refresh the assessment before retrying.');
  })().catch(async error=>{
    if(uploadId&&!finishing) {
      try { await request('/'+uploadId+'/cancel','POST',undefined,AbortSignal.timeout(10000)); } catch { /* bounded server cleanup on expiry */ }
    }
    throw error;
  });
  return {promise,abort:()=>controller.abort()};
}

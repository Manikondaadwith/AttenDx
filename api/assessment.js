import { originDecision } from '../server/attendx-gateway-core.js';
const site='https://atten-dx.vercel.app';
const upstream='https://manikondaadwith-attendx-backend.hf.space';
const routes=[["GET", "/api/auth/assessment-email-preference", 0, "json", null], ["PUT", "/api/auth/assessment-email-preference", 1024, "json", null], ["POST", "/api/account/delete", 16384, "json", null], ["POST", "/api/recording-uploads/[0-9a-f]{32}/chunk-binary/[0-2]/[0-9]{1,9}", 4194304, "binary", null], ["POST", "/api/multimodal/[A-Za-z0-9_-]{1,80}/cognitive-pdf-import", 2800000, "json", null], ["GET", "/api/onboarding", 0, "json", null], ["POST", "/api/workspace-analyses", 16384, "json", null], ["GET", "/api/participants", 0, "json", null], ["POST", "/api/participants", 16384, "json", null], ["GET", "/api/assessment-sessions", 0, "json", null], ["POST", "/api/assessment-sessions", 16384, "json", null], ["GET", "/api/assessment-sessions/[A-Za-z0-9_-]{1,80}", 0, "json", "attempt"], ["POST", "/api/assessment-sessions/[A-Za-z0-9_-]{1,80}/consent", 16384, "json", null], ["GET", "/api/assessment-sessions/[A-Za-z0-9_-]{1,80}/readiness", 0, "json", null], ["GET", "/api/assessment-sessions/[A-Za-z0-9_-]{1,80}/cognitive-pdf", 0, "pdf", "cognitivePdf"], ["POST", "/api/assessment-sessions/[A-Za-z0-9_-]{1,80}/cognitive-email/retry", 0, "json", null], ["GET", "/api/multimodal/[A-Za-z0-9_-]{1,80}", 0, "json", null], ["PUT", "/api/multimodal/[A-Za-z0-9_-]{1,80}/details", 16384, "json", null], ["PUT", "/api/multimodal/[A-Za-z0-9_-]{1,80}/delivery", 16384, "json", null], ["POST", "/api/multimodal/[A-Za-z0-9_-]{1,80}/abandon", 0, "json", null], ["GET", "/api/behavioral-sessions", 0, "json", "assessment_session_id"], ["POST", "/api/behavioral-sessions", 2100000, "json", null], ["GET", "/api/focus-checkpoints", 0, "json", null], ["POST", "/api/focus-checkpoints", 16384, "json", null], ["POST", "/api/focus-checkpoints/[A-Za-z0-9_-]{1,80}/claim", 16384, "json", null], ["PUT", "/api/focus-checkpoints/[A-Za-z0-9_-]{1,80}", 2100000, "json", null], ["DELETE", "/api/focus-checkpoints/[A-Za-z0-9_-]{1,80}", 0, "json", "revision"], ["PATCH", "/api/onboarding/profile", 16384, "json", null], ["GET", "/api/reports", 0, "json", null], ["GET", "/api/reports/[A-Za-z0-9_-]{1,80}", 0, "json", null], ["GET", "/api/reports/[A-Za-z0-9_-]{1,80}/pdf", 0, "pdf", "reportPdf"], ["GET", "/api/reports/[A-Za-z0-9_-]{1,80}/cognitive-pdf", 0, "pdf", "reportPdf"], ["POST", "/api/recording-uploads/start", 16384, "json", null], ["POST", "/api/recording-uploads/[0-9a-f]{32}/chunk", 4200000, "json", null], ["POST", "/api/recording-uploads/[0-9a-f]{32}/finish", 0, "json", null], ["GET", "/api/recording-uploads/[0-9a-f]{32}/status", 0, "json", null], ["POST", "/api/recording-uploads/[0-9a-f]{32}/cancel", 0, "json", null], ["POST", "/api/analysis-sessions/[A-Za-z0-9_-]{1,80}", 0, "json", "expected_source"], ["GET", "/api/analysis-jobs/[A-Za-z0-9_-]{1,80}", 0, "json", null], ["GET", "/api/assessment-sessions/[A-Za-z0-9_-]{1,80}/recordings/[A-Za-z0-9_-]{1,80}/preview", 0, "json", null], ["GET", "/api/reports/[A-Za-z0-9_-]{1,80}/visuals", 0, "json", "visuals"], ["POST", "/api/multimodal/[A-Za-z0-9_-]{1,80}/cognitive-history/[A-Za-z0-9_-]{1,80}", 0, "json", null], ["GET", "/api/multimodal/[A-Za-z0-9_-]{1,80}/cognitive-history/[A-Za-z0-9_-]{1,80}/pdf", 0, "pdf", null], ["POST", "/api/multimodal/[A-Za-z0-9_-]{1,80}/retry-email", 0, "json", null]];
const blocked=[["POST", "/api/uploads/(eeg|mri)"], ["POST", "/api/preview-sessions/[A-Za-z0-9_-]{1,80}"], ["POST", "/api/multimodal/[A-Za-z0-9_-]{1,80}/cognitive-report"]];
export function classify(method,raw) {
 if(typeof raw!=='string'||raw.length>700||!raw.startsWith('/api/')||/[%#\\\s]/.test(raw))return null;
 const u=new URL(raw,site);
 if(u.origin!==site||u.pathname!==raw.split('?')[0])return null;
 for(const [verb,pattern,limit,kind,param] of routes){
  if(method!==verb||!new RegExp('^'+pattern+'$').test(u.pathname))continue;
  const entries=[...u.searchParams];
  if(param==='visuals'){
   const patterns={"kind": "eeg|spectrum|mri-summary|mri", "condition": "EC|EO", "electrode": "[A-Za-z0-9_-]{1,20}", "mode": "original|gray|tissue", "plane": "axial|coronal|sagittal", "index": "[0-9]{1,4}", "tissue": "[0-3]"};
   if(entries.length>Object.keys(patterns).length||new Set(entries.map(([k])=>k)).size!==entries.length||!entries.some(([k])=>k==='kind'))return null;
   if(!entries.every(([k,v])=>Object.hasOwn(patterns,k)&&new RegExp('^(?:'+patterns[k]+')$').test(v)))return null;
   return {u,limit,kind};
  }
  if(param==='cognitivePdf'||param==='reportPdf'){
   if(new Set(entries.map(([name])=>name)).size!==entries.length)return null;
   if(!entries.every(([k,v])=>(k==='preview'&&v==='true')||(param==='cognitivePdf'&&k==='attempt'&&/^[A-Za-z0-9_-]{1,65}$/.test(v))))return null;
   return {u,limit,kind};
  }
  if(!entries.length){if(param==='revision')return null;return {u,limit,kind};}
  if(entries.length!==1||entries[0][0]!==param)return null;
  const v=entries[0][1];
  if(param==='revision'? !/^[0-9]{1,10}$/.test(v):param==='attempt'? !/^[A-Za-z0-9_-]{1,65}$/.test(v):! /^[A-Za-z0-9_-]{1,80}$/.test(v))return null;
  return {u,limit,kind};
 }
 if(blocked.some(([verb,pattern])=>method===verb&&new RegExp('^'+pattern+'$').test(u.pathname)))return {blocked:true};
 return null;
}
export function makeAssessmentHandler(fetcher=fetch,env=process.env){return async (req,res)=>{
 res.setHeader('Cache-Control','no-store');res.setHeader('X-Content-Type-Options','nosniff');res.setHeader('X-Attendx-Assessment-Version','assessment-v3');
 const fail=(s,detail)=>res.status(s).json({detail});
 let route;try{
  const u=new URL(req.url,site);const vals=u.searchParams.getAll('route');const q=req.query?.route;
  if(vals.length>1||Object.keys(req.query||{}).some(k=>k!=='route')||[...u.searchParams.keys()].some(k=>k!=='route')||(q!==undefined&&typeof q!=='string')||(q!==undefined&&vals.length&&q!==vals[0]))return fail(400,'Invalid assessment path.');
  route=classify(req.method,q??vals[0]);
 }catch{return fail(400,'Invalid assessment path.');}
 if(!route)return fail(404,'Assessment API operation is not available.');
 if(req.method!=='GET'&&originDecision(req.headers)!=='allowed')return fail(403,'Request origin not allowed.');
 const token=req.headers.authorization,hf=env.ATTENDX_HF_TOKEN,key=env.ATTENDX_GATEWAY_SECRET;
 if(typeof token!=='string'||!token.startsWith('Bearer ')||token.length<=7||token.length>4096)return fail(401,'Sign in required.');
 if(route.blocked)return fail(409,'This direct scientific operation is disabled. Use the guided recording upload; report jobs remain disabled.');
 if(!hf?.startsWith('hf_')||! /^[0-9a-f]{64}$/.test(key||''))return fail(503,'Gateway is not configured.');
 const headers={'Authorization':`Bearer ${hf}`,'X-Attendx-Gateway':key,'X-Attendx-Session':token,'Accept':route.kind==='pdf'?'application/pdf, application/json':'application/json'};
 let body;
 if(route.kind==='binary'){
  if(req.headers['content-type']?.split(';')[0].toLowerCase()!=='application/octet-stream')return fail(415,'Binary body required.');
  try{body=req.body;}catch{return fail(400,'Invalid binary body.');}
  if(!Buffer.isBuffer(body)||!body.length)return fail(400,'Invalid binary body.');
  if(body.length>route.limit)return fail(413,'Recording chunk too large.');
  headers['Content-Type']='application/octet-stream';
 }else if(route.limit){
  if(req.headers['content-type']?.split(';')[0].toLowerCase()!=='application/json')return fail(415,'JSON required.');
  try{const x=typeof req.body==='string'?JSON.parse(req.body):req.body;if(!x||typeof x!=='object'||Array.isArray(x))throw Error();body=JSON.stringify(x);}catch{return fail(400,'Invalid JSON.');}
  if(Buffer.byteLength(body)>route.limit)return fail(413,'Assessment request too large.');headers['Content-Type']='application/json';
 }
 try{
  const r=await fetcher(upstream+route.u.pathname+route.u.search,{method:req.method,headers,body,redirect:'manual',signal:AbortSignal.timeout(55000)});
  if(r.status===204)return res.status(204).end();
  const ct=(r.headers.get('content-type')||'').split(';')[0];
  if(r.status>=300&&r.status<400)return fail(502,'Private assessment backend redirected.');
  if(r.status>=500){res.setHeader('X-Attendx-Upstream-Status',String(r.status));if(route.u.pathname.startsWith('/api/recording-uploads/') && ct==='application/json' && r.status===503){return fail(503,'Recording intake unavailable. Verify authorized storage and backend status.');}return fail(502,'Assessment backend unavailable. Check private logs.');}
  if(r.ok&&route.kind==='pdf'&&ct==='application/pdf'){
   const bytes=Buffer.from(await r.arrayBuffer());if(bytes.length>4000000)return fail(413,'Report is too large for this gateway.');
   const path=route.u.pathname;
   const filename=path.endsWith('/cognitive-pdf')?'AttenDx-cognitive-report.pdf':
    path.includes('/cognitive-history/')?'AttenDx-verified-cognitive-source.pdf':'AttenDx-report.pdf';
   const disposition=route.u.searchParams.get('preview')==='true'?'inline':'attachment';
   res.setHeader('Content-Type','application/pdf');res.setHeader('Content-Disposition',`${disposition}; filename="${filename}"`);return res.status(r.status).send(bytes);
  }
  if(ct!=='application/json')return fail(502,'Private assessment backend returned an invalid response.');
  const text=await r.text();if(Buffer.byteLength(text)>4000000)return fail(413,'Assessment response too large.');
  const data=JSON.parse(text);return res.status(r.status).json(data);
 }catch{return fail(502,'Private assessment connection failed.');}
};}
export default makeAssessmentHandler();

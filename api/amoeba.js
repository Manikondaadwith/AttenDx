import { Readable } from 'node:stream';
import { pipeline } from 'node:stream/promises';
import { originDecision } from '../server/attendx-gateway-core.js';
const origin = 'https://atten-dx.vercel.app';
const upstream = 'https://manikondaadwith-attendx-backend.hf.space';
const ops = new Map([['history',['GET','']], ['draft',['PUT','/draft']], ['turn',['POST','/turn']], ['stop',['POST','/stop']], ['stream',['GET','/stream']]]);
export function resolveOperation(req) {
  try {
    const u = new URL(req.url,origin);
    const values = u.searchParams.getAll('op');
    const q = req.query?.op;
    if (values.length > 1 || (q !== undefined && typeof q !== 'string') || (q !== undefined && values.length && q !== values[0])) return null;
    if ([...u.searchParams.keys()].some(k=>k !== 'op') || Object.keys(req.query || {}).some(k=>k !== 'op')) return null;
    const op = q ?? values[0] ?? 'history';
    return ops.has(op) ? op : null;
  } catch { return null; }
}
export function makeAmoebaHandler(fetcher=fetch,env=process.env) {
 return async function handler(req,res) {
  res.setHeader('Cache-Control','no-store');
  res.setHeader('X-Content-Type-Options','nosniff');
  res.setHeader('X-Attendx-Amoeba-Version','amoeba-v1');
  const fail=(status,detail)=>res.status(status).json({detail});
  const op=resolveOperation(req);
  if(!op) return fail(400,'Invalid assistant operation.');
  const [method,suffix]=ops.get(op);
  if(req.method!==method) return fail(405,'Method not allowed.');
  if(method!=='GET' && originDecision(req.headers)!=='allowed') return fail(403,'Request origin not allowed.');
  const hf=env.ATTENDX_HF_TOKEN, key=env.ATTENDX_GATEWAY_SECRET, token=req.headers.authorization;
  if(!hf?.startsWith('hf_') || !/^[0-9a-f]{64}$/.test(key||'')) return fail(503,'Gateway is not configured.');
  if(typeof token!=='string' || !token.startsWith('Bearer ') || token.length>4096 || token.length<=7) return fail(401,'Sign in required.');
  const headers={'Authorization':`Bearer ${hf}`,'X-Attendx-Gateway':key,'X-Attendx-Session':token,'Accept':op==='stream'?'text/event-stream':'application/json'};
  let body;
  if(op==='draft'||op==='turn') {
    if(req.headers['content-type']?.split(';')[0].toLowerCase()!=='application/json') return fail(415,'JSON required.');
    try {const parsed=typeof req.body==='string'?JSON.parse(req.body):req.body;if(!parsed||typeof parsed!=='object'||Array.isArray(parsed)) throw Error();body=JSON.stringify(parsed);}
    catch {return fail(400,'Invalid JSON.');}
    if(Buffer.byteLength(body)>(op==='draft'?40000:16384)) return fail(413,'Request too large.');
    headers['Content-Type']='application/json';
  }
  const controller=new AbortController();
  const timer=setTimeout(()=>controller.abort(),55000);
  const close=()=>controller.abort();
  res.once('close',close);
  try {
    const r=await fetcher(`${upstream}/api/amoeba${suffix}`,{method,headers,body,redirect:'manual',signal:controller.signal});
    if(r.status===204) return res.status(204).end();
    const ct=r.headers.get('content-type')||'';
    if(r.status>=300&&r.status<400) return fail(502,'Private assistant backend redirected.');
    if(op==='stream'&&r.status===200&&ct.includes('text/event-stream')&&r.body) {
      res.status(200);res.setHeader('Content-Type','text/event-stream; charset=utf-8');res.setHeader('X-Accel-Buffering','no');
      await pipeline(Readable.fromWeb(r.body),res);return;
    }
    if(!ct.includes('application/json')) return fail(502,'Private assistant backend returned an invalid response.');
    const data=await r.json();
    const retry=r.headers.get('retry-after');if(retry&&/^\d+$/.test(retry))res.setHeader('Retry-After',retry);
    if(r.status>=500) return fail(502,'Assistant backend unavailable.');
    return res.status(r.status).json(data);
  } catch {if(!res.headersSent&&!res.destroyed)return fail(502,'Assistant connection failed.');if(!res.destroyed)res.end();}
  finally {clearTimeout(timer);res.removeListener('close',close);}
 };
}
export default makeAmoebaHandler();

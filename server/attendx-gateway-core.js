// Server-side Vercel function. Never expose host or application credentials.
const upstream = 'https://manikondaadwith-attendx-backend.hf.space';
const origin = 'https://atten-dx.vercel.app';
const posts = new Set(['auth/signup/request-code','auth/signup/resend-code','auth/signup/verify-code','auth/signup','auth/password-reset/request-code','auth/password-reset/resend-code','auth/password-reset/verify-code','auth/password-reset','auth/signin','auth/signout']);
posts.add('onboarding');
const gets = new Set(['health','gateway-check','auth/session','onboarding','assessment-sessions','reports']);
const workspace = new Set(['onboarding','assessment-sessions','reports']);
const reply = (res, status, detail) => res.status(status).json({detail});
// Only the direct authentication function accepts an operation parameter.
export function resolveAuthRoute(req) {
  const q = req.query?.route;
  if (q !== undefined && typeof q !== 'string') return null;
  let u;
  try { if (typeof req.url === 'string') u = new URL(req.url, origin); }
  catch { return null; }
  const vals = u ? u.searchParams.getAll('route') : [];
  if (vals.length > 1 || (q !== undefined && vals.length && q !== vals[0])) return null;
  const path = q ?? vals[0];
  return typeof path === 'string' && path.startsWith('auth/') && (posts.has(path) || gets.has(path)) ? path : null;
}
// Check browser origin against the fixed production domain, never a wildcard.
export function originDecision(headers) {
  const o = headers.origin;
  const site = headers['sec-fetch-site'];
  const ref = headers.referer;
  if (site !== undefined && site !== 'same-origin') return 'not-same-origin';
  if (o !== undefined) return o === origin ? 'allowed' : 'origin-mismatch';
  if (ref !== undefined) {
    if (typeof ref !== 'string') return 'referer-mismatch';
    try { return new URL(ref).origin === origin ? 'allowed' : 'referer-mismatch'; }
    catch { return 'referer-mismatch'; }
  }
  // Browser-provided Fetch Metadata can establish same-origin even when
  // the proxy omits Origin/Referer. Require the exact canonical host too.
  if (site === 'same-origin' && headers.host === new URL(origin).host) return 'allowed';
  return 'origin-unavailable';
}
export function makeHandler(fetcher=fetch, env=process.env, fixedPath=null) {
  return async function handler(req,res) {
    res.setHeader('Cache-Control','no-store');
    res.setHeader('X-Content-Type-Options','nosniff');
    res.setHeader('X-Attendx-Gateway-Version','workspace-v1');
    const path=fixedPath ?? resolveAuthRoute(req);
    if(path===null) return reply(res,400,'Invalid API path.');
    if(!(req.method==='GET' && gets.has(path) || req.method==='POST' && posts.has(path))) return reply(res,503,'This workflow is disabled during the owner authentication pilot.');
    if (req.method === 'POST') {
      const verdict = originDecision(req.headers);
      if (verdict !== 'allowed') {
        res.setHeader('X-Attendx-Origin-Check', verdict);
        return reply(res,403,'Request origin not allowed.');
      }
    }
    const hf=env.ATTENDX_HF_TOKEN, key=env.ATTENDX_GATEWAY_SECRET;
    if(!hf?.startsWith('hf_') || !/^[0-9a-f]{64}$/.test(key||'')) return reply(res,503,'Gateway is not configured.');
    const headers={'Authorization':`Bearer ${hf}`,'X-Attendx-Gateway':key,'Accept':'application/json'};
    if(path==='auth/session' || path==='auth/signout' || workspace.has(path)) {
      const token=req.headers.authorization;
      if(typeof token!=='string' || !token.startsWith('Bearer ') || token.length>4096) return reply(res,401,'Sign in required.');
      headers['X-Attendx-Session']=token;
    }
    let body;
    if(req.method==='POST' && path!=='auth/signout') {
      if(req.headers['content-type']?.split(';')[0].toLowerCase()!=='application/json') return reply(res,415,'JSON required.');
      try { const parsed=typeof req.body==='string'?JSON.parse(req.body):req.body; if(!parsed||typeof parsed!=='object'||Array.isArray(parsed)) throw Error(); body=JSON.stringify(parsed); }
      catch {return reply(res,400,'Invalid JSON.');}
      if(Buffer.byteLength(body)>16384) return reply(res,413,'Request too large.');
      headers['Content-Type']='application/json';
    }
    try {
      const r=await fetcher(`${upstream}/api/${path}`,{method:req.method,headers,body,redirect:'manual',signal:AbortSignal.timeout(55000)});
      if(r.status===204) return res.status(204).end();
      if(r.status>=300&&r.status<400 || !r.headers.get('content-type')?.includes('application/json')) return reply(res,502,'Private backend unavailable.');
      if(r.status>=500) return reply(res,502,'Backend service unavailable.');
      const data=await r.json();
      const retry=r.headers.get('retry-after');
      if(retry&&/^\d+$/.test(retry)) res.setHeader('Retry-After',retry);
      return res.status(r.status).json(data);
    } catch {return reply(res,502,'Private backend connection failed.');}
  };
}

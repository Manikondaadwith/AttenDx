import { usesVercelGateway } from "./apiUrl.js";

// Same-origin, direct Vercel function; no rewrite-derived route parameters.
const allowed = new Set(['signup/request-code','signup/resend-code','signup/verify-code','signup','password-reset/request-code','password-reset/resend-code','password-reset/verify-code','password-reset','signin','signout','session']);
export function pilotAuthUrl(path) {
  const prefix='/api/auth/';
  if (typeof path !== 'string' || !path.startsWith(prefix) || !allowed.has(path.slice(prefix.length))) throw new Error('Unknown account operation');
  return usesVercelGateway ? '/api/attendx-gateway?route='+encodeURIComponent(path.slice('/api/'.length)) : path;
}

import { usesVercelGateway } from "./apiUrl.js";

// Vercel pilot transport: no wildcard rewrite and no host token in the browser.
export function pilotAssessmentUrl(path) {
  const u = new URL(path, window.location.origin);
  if (u.origin !== window.location.origin || !u.pathname.startsWith('/api/')) throw new Error('Invalid assessment API path.');
  return usesVercelGateway ? '/api/assessment?route='+encodeURIComponent(u.pathname+u.search) : path;
}

export const AMOEBA_SIZES = [
  { width: 320, height: 400 },
  { width: 400, height: 500 },
  { width: 600, height: 620 },
];
export const DEFAULT_AMOEBA_SIZE = 1;
const STORAGE_KEY = "attendx-amoeba-window";
const MARGIN = 12;

const clamp = (value, low, high) => Math.min(Math.max(value, low), Math.max(low, high));

export function amoebaSessionKey(token) {
  // The API verifies the signature. The browser only uses the claims to scope UI preferences.
  try {
    const encoded = token.split(".")[0].replace(/-/g, "+").replace(/_/g, "/");
    const claims = JSON.parse(atob(encoded));
    if (claims.sid && claims.user_id && claims.expires * 1000 > Date.now()) {
      return `${claims.user_id}:${claims.sid}`;
    }
  } catch { /* An unauthenticated or legacy token has no AMOEBA preferences. */ }
  return null;
}

const EXPLANATION_KEY="attendx-amoeba-explanation-read";
export function readExplanationSeen(sessionKey){try{const value=JSON.parse(sessionStorage.getItem(EXPLANATION_KEY));return new Set(sessionKey&&value?.sessionKey===sessionKey&&Array.isArray(value.ids)?value.ids:[]);}catch{return new Set();}}
export function saveExplanationSeen(sessionKey,seen){if(sessionKey)try{sessionStorage.setItem(EXPLANATION_KEY,JSON.stringify({sessionKey,ids:[...seen].slice(-100)}));}catch{/* optional storage */}}
export const explanationUnread=(explanation,id,seen)=>Boolean(explanation&&id&&!seen.has(id));
export function clearAmoebaWindow() {
  try { sessionStorage.removeItem(STORAGE_KEY);sessionStorage.removeItem(EXPLANATION_KEY); } catch { /* Storage is optional. */ }
}

export function readAmoebaWindow(sessionKey) {
  const fallback = { size: DEFAULT_AMOEBA_SIZE, position: null, scrollTop: 0, following: true, privacySeen: false };
  try {
    const record = JSON.parse(sessionStorage.getItem(STORAGE_KEY));
    if (!record || !sessionKey || record.sessionKey !== sessionKey) return fallback;
    return { ...fallback, ...record.preferences };
  } catch { return fallback; }
}

export function saveAmoebaWindow(sessionKey, preferences) {
  if (!sessionKey) return;
  try { sessionStorage.setItem(STORAGE_KEY, JSON.stringify({ sessionKey, preferences })); } catch { /* Storage is optional. */ }
}

export function amoebaViewport() {
  const viewport = window.visualViewport;
  return {
    x: viewport?.offsetLeft ?? 0,
    y: viewport?.offsetTop ?? 0,
    width: viewport?.width ?? document.documentElement.clientWidth,
    height: viewport?.height ?? window.innerHeight,
  };
}

export const isAmoebaCompact = viewport => viewport.width <= 540 || viewport.height <= 430;

export function amoebaLauncher(viewport) {
  const small = viewport.width <= 540 || viewport.height <= 430;
  const size = small ? 68 : 84;
  const right = small ? 12 : 22;
  const bottom = small ? 12 : 20;
  return {
    x: viewport.x + viewport.width - size - right,
    y: viewport.y + viewport.height - size - bottom,
    width: size, height: size,
  };
}

export function fitAmoebaBox(viewport, box) {
  const marginX = Math.min(MARGIN, viewport.width / 8);
  const marginY = Math.min(MARGIN, viewport.height / 8);
  const width = Math.min(box.width, viewport.width - marginX * 2);
  const height = Math.min(box.height, viewport.height - marginY * 2);
  return {
    width, height,
    x: clamp(box.x, viewport.x + marginX, viewport.x + viewport.width - width - marginX),
    y: clamp(box.y, viewport.y + marginY, viewport.y + viewport.height - height - marginY),
  };
}

export function amoebaWindowBox(viewport, size, position) {
  const launcher = amoebaLauncher(viewport);
  if (isAmoebaCompact(viewport)) {
    return fitAmoebaBox(viewport, {
      x: viewport.x + (viewport.width - Math.min(600, viewport.width - MARGIN * 2)) / 2,
      y: viewport.y + MARGIN, width: Math.min(600, viewport.width), height: viewport.height,
    });
  }
  const dimensions = AMOEBA_SIZES[size];
  const x = launcher.x + launcher.width - dimensions.width;
  const aboveLauncher = launcher.y - 10 - dimensions.height;
  const y = aboveLauncher >= viewport.y + MARGIN ? aboveLauncher : viewport.y + viewport.height - dimensions.height - MARGIN;
  return fitAmoebaBox(viewport, { ...dimensions, ...(position || { x, y }) });
}

export function amoebaDragBox(viewport, box, dx, dy, resizing) {
  if (!resizing) return fitAmoebaBox(viewport, { ...box, x: box.x + dx, y: box.y + dy });
  const width = clamp(box.width - dx, AMOEBA_SIZES[0].width, AMOEBA_SIZES.at(-1).width);
  const height = clamp(box.height + dy, AMOEBA_SIZES[0].height, AMOEBA_SIZES.at(-1).height);
  return fitAmoebaBox(viewport, { x: box.x + box.width - width, y: box.y, width, height });
}

export function nearestAmoebaSize(viewport, box, fallback) {
  const distance = size => {
    const candidate = fitAmoebaBox(viewport, { ...size, x: box.x, y: box.y });
    return Math.hypot(candidate.width - box.width, candidate.height - box.height);
  };
  return AMOEBA_SIZES.reduce((nearest, size, index) =>
    distance(size) < distance(AMOEBA_SIZES[nearest]) ? index : nearest, fallback);
}

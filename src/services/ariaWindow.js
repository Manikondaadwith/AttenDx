export const ARIA_SIZES = [
  { width: 320, height: 400 },
  { width: 400, height: 500 },
  { width: 600, height: 620 },
];
export const DEFAULT_ARIA_SIZE = 1;
const STORAGE_KEY = "attendx-aria-window";
const MARGIN = 12;

const clamp = (value, low, high) => Math.min(Math.max(value, low), Math.max(low, high));

export function ariaSessionKey(token) {
  // The API verifies the signature. The browser only uses the claims to scope UI preferences.
  try {
    const encoded = token.split(".")[0].replace(/-/g, "+").replace(/_/g, "/");
    const claims = JSON.parse(atob(encoded));
    if (claims.sid && claims.user_id && claims.expires * 1000 > Date.now()) {
      return `${claims.user_id}:${claims.sid}`;
    }
  } catch { /* An unauthenticated or legacy token has no ARIA preferences. */ }
  return null;
}

export function clearAriaWindow() {
  try { sessionStorage.removeItem(STORAGE_KEY); } catch { /* Storage is optional. */ }
}

export function readAriaWindow(sessionKey) {
  const fallback = { size: DEFAULT_ARIA_SIZE, position: null, scrollTop: 0, following: true, privacySeen: false };
  try {
    const record = JSON.parse(sessionStorage.getItem(STORAGE_KEY));
    if (!record || !sessionKey || record.sessionKey !== sessionKey) return fallback;
    return { ...fallback, ...record.preferences };
  } catch { return fallback; }
}

export function saveAriaWindow(sessionKey, preferences) {
  if (!sessionKey) return;
  try { sessionStorage.setItem(STORAGE_KEY, JSON.stringify({ sessionKey, preferences })); } catch { /* Storage is optional. */ }
}

export function ariaViewport() {
  const viewport = window.visualViewport;
  return {
    x: viewport?.offsetLeft ?? 0,
    y: viewport?.offsetTop ?? 0,
    width: viewport?.width ?? document.documentElement.clientWidth,
    height: viewport?.height ?? window.innerHeight,
  };
}

export const isAriaCompact = viewport => viewport.width <= 540 || viewport.height <= 430;

export function ariaLauncher(viewport) {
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

export function fitAriaBox(viewport, box) {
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

export function ariaWindowBox(viewport, size, position) {
  const launcher = ariaLauncher(viewport);
  if (isAriaCompact(viewport)) {
    return fitAriaBox(viewport, {
      x: viewport.x + (viewport.width - Math.min(600, viewport.width - MARGIN * 2)) / 2,
      y: viewport.y + MARGIN, width: Math.min(600, viewport.width), height: viewport.height,
    });
  }
  const dimensions = ARIA_SIZES[size];
  const x = launcher.x + launcher.width - dimensions.width;
  const aboveLauncher = launcher.y - 10 - dimensions.height;
  const y = aboveLauncher >= viewport.y + MARGIN ? aboveLauncher : viewport.y + viewport.height - dimensions.height - MARGIN;
  return fitAriaBox(viewport, { ...dimensions, ...(position || { x, y }) });
}

export function ariaDragBox(viewport, box, dx, dy, resizing) {
  if (!resizing) return fitAriaBox(viewport, { ...box, x: box.x + dx, y: box.y + dy });
  const width = clamp(box.width - dx, ARIA_SIZES[0].width, ARIA_SIZES.at(-1).width);
  const height = clamp(box.height + dy, ARIA_SIZES[0].height, ARIA_SIZES.at(-1).height);
  return fitAriaBox(viewport, { x: box.x + box.width - width, y: box.y, width, height });
}

export function nearestAriaSize(viewport, box, fallback) {
  const distance = size => {
    const candidate = fitAriaBox(viewport, { ...size, x: box.x, y: box.y });
    return Math.hypot(candidate.width - box.width, candidate.height - box.height);
  };
  return ARIA_SIZES.reduce((nearest, size, index) =>
    distance(size) < distance(ARIA_SIZES[nearest]) ? index : nearest, fallback);
}

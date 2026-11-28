const storageKey = "attendx-signup-challenge";

export function readSignupDraft() {
  try {
    const draft = JSON.parse(window.sessionStorage.getItem(storageKey));
    if (draft && typeof draft.email === "string" && typeof draft.challenge === "string"
      && Number.isFinite(draft.resendAt) && draft.expiresAt > Date.now()) return draft;
    clearSignupDraft();
  } catch {
    clearSignupDraft();
  }
  return null;
}

export function writeSignupDraft(draft) {
  try {
    const { email, challenge, resendAt, expiresAt } = draft;
    window.sessionStorage.setItem(storageKey, JSON.stringify({email, challenge, resendAt, expiresAt}));
  } catch { /* Signup still works in memory when storage is unavailable. */ }
}

export function clearSignupDraft() {
  try { window.sessionStorage.removeItem(storageKey); }
  catch { /* Storage can be unavailable in restricted browser contexts. */ }
}

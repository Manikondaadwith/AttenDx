// The tour visits read-only landing routes. It never invokes assessment actions.
export const TOUR_STEPS = Object.freeze([
  {page:"Overview", selector:".ad-analysis-cards", title:"Your workspace", text:"Start a combined EEG, MRI and cognitive analysis, or take a standalone cognitive assessment without recordings. Your two latest activities appear below."},
  {page:"Multimodal analysis", selector:".amfn-journey", title:"Multimodal analysis", text:"Enter the participant details and confirm permission. Then add the resting-state EEG (.set and matching channels.tsv, plus .fdt if required), the T1 MRI (.nii or .nii.gz and matching acquisition JSON), and cognitive measurements. Follow the three stages shown here; files are checked before analysis. You can take the cognitive tasks, import a compatible AttenDx PDF or reuse an eligible assessment from History. No files are needed for this tour."},
  {page:"Cognitive assessment", selector:".focus-hero", title:"Cognitive assessment", text:"Complete the attention, focus and flexibility tasks. Read the instructions before each task and respond as accurately as you can. Your completed cognitive report is saved independently and can be reused in a compatible multimodal analysis."},
  {page:"Analysis History", selector:".history-heading", title:"Reports and history", text:"Completed analyses appear here. Search by Analysis ID or date, reopen a report or download its PDF. Multimodal reports include the model output, EEG maps, MRI measurements and cognitive performance. Completed PDFs are emailed automatically to your verified email for authorized self-assessments by default; you can change this in Account settings."},
  {page:"Research Brief", selector:".ad-brief-hero", title:"The research behind AttenDx", text:"Explore the model architecture, dataset, evaluation metrics, methodology and limitations. AttenDx is a research application, not a clinical diagnostic service."},
  {page:"Overview", selector:".ad-amoeba-launch", title:"Meet Amoeba", text:"Use the floating Amoeba button to ask about the application or understand a report. When a report is ready, Amoeba can offer an automatic explanation. Open the chatbot when you want to read it or ask a follow-up."},
  {page:"Help & guidance", selector:".ad-contact-card", title:"You're ready to explore", text:"Your reports are emailed automatically when ready under the default eligible self-assessment settings. For questions, ask Amoeba or contact the AttenDx team here. Finish the tour to return to Overview."},
]);
const key = accountId => `attendx-workspace-tour-v1:${accountId}`;
export function pendingTour(accountId, storage) {
  try { return storage.getItem(key(accountId)) === "pending"; } catch { return false; }
}
export function rememberTour(accountId, pending, storage) {
  try { storage.setItem(key(accountId), pending ? "pending" : "finished"); } catch { /* The in-memory tour still works. */ }
}
export function moveTour(index, direction) {
  return Math.min(TOUR_STEPS.length - 1, Math.max(0, index + direction));
}
// Pad and clip the spotlight to the visible viewport; never highlight an offscreen target.
export function spotlightRect(rect, width, height, pad = 8) {
  if (!rect || rect.width <= 0 || rect.height <= 0 || width <= 0 || height <= 0 ||
      rect.right <= 0 || rect.bottom <= 0 || rect.left >= width || rect.top >= height) return null;
  const left = Math.max(0, rect.left - pad), top = Math.max(0, rect.top - pad);
  const right = Math.min(width, rect.right + pad), bottom = Math.min(height, rect.bottom + pad);
  if (right <= left || bottom <= top) return null;
  return {left, top, width:right-left, height:bottom-top};
}

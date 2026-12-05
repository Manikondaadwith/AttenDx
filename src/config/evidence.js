import candidates from "./frozenCandidates.json" with { type: "json" };

export { candidates };
export const researchModelName = "Attention-free Multimodal Fusion Network (AMFN)";
export const researchPaperTitle = "Multimodal Neuroimaging and Behavioral Feature Fusion for ADHD Classification";

export function negativePredictiveValue({ TN, FN }) {
  return TN / (TN + FN);
}
export const selectedResearchModel = candidates.find(
  candidate => candidate.id === "SHRINK__EEG_A__MRI_VBM__BEH_E+BEH_F@@BALANCED",
);
export const cohorts = {
  development: { label: "Development", adhd: 266, nodx: 44 },
  historical: { label: "Historical evaluation", adhd: 69, nodx: 11 },
};

/** @typedef {{eeg: number, mri: number, behavior: number}} ModalityScores */
/** @typedef {{configurationId: string, baseScores: ModalityScores, rawFusionScore: number, standardizedScore: number, calibratedScore: number, calibratedThreshold: number}} InferenceEvidence */

export function recordingStatus(asset) {
  if (!asset) return "Awaiting file";
  if (asset.validation_status === "passed") return "Structure checked";
  return "Received · review required";
}

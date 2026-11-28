import candidates from "./frozenCandidates.json" with { type: "json" };

export { candidates };
export const selectedResearchModel = candidates.find(
  candidate => candidate.id === "SHRINK__EEG_A__MRI_VBM__BEH_E+BEH_F@@BALANCED",
);
export const cohorts = {
  development: { label: "Development", adhd: 266, nodx: 44 },
  historical: { label: "Historical test", adhd: 69, nodx: 11 },
};

export const modelDescriptions = {
  EEG_A: "Residual neural network with a linear skip and a small nonlinear branch. Uses 37 eyes-closed spectral features plus missingness indicators.",
  EEG_B: "Class-balanced regularized logistic regression with the same 74 transformed EEG inputs as EEG_A.",
  MRI_C: "Regional gray-matter residual classifier blended with a metadata logistic regression.",
  MRI_D: "Multiple-kernel SVM combining global DCT, atlas and grid gray matter, MedicalNet embeddings, and metadata.",
  MRI_VBM: "Regularized logistic regression on 256 fold-selected gray-matter voxels, blended with a metadata score.",
  BEH_E: "Regularized discriminant analysis with five fitted impulsivity measures and verified NIH Flanker and Card Sort scores.",
  BEH_F: "Regularized logistic regression using the five fitted impulsivity measures.",
};

/** @typedef {{eeg: number, mri: number, behavior: number}} ModalityScores */
/** @typedef {{configurationId: string, baseScores: ModalityScores, rawFusionScore: number, standardizedScore: number, calibratedScore: number, calibratedThreshold: number}} InferenceEvidence */

export function recordingStatus(asset) {
  if (!asset) return "Awaiting file";
  if (asset.validation_status === "passed") return "Structure checked";
  return "Received · review required";
}

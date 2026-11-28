// Existing preview settings. They remain centralized until a protocol owner
// supplies an approved, sourced specification. Do not treat as HBN SAAT.
const previewSettings = {
  version: "attendx-signal-observatory-preview-1.0",
  mode: "simulation",
  responseMethod: "keyboard-space",
  conditions: ["sustained_attention", "inhibitory_control"],
  scoredTrialsPerCondition: 20,
  stimulusDurationMs: 650,
  interTrialIntervalMs: 200,
  responseWindowMs: 350,
  targetProbability: 0.5,
  supportsResponseCriterion: false,
  protocolStatus: "provisional_unvalidated",
  unresolvedSpecifications: [
    "Approved protocol source and research-owner sign-off.",
    "Stimulus duration, inter-stimulus timing, and response-window duration.",
    "Task duration or scored-trial count and target frequency for each condition.",
    "Validation of the preview schedule and task length for the intended study.",
  ],
};

const stimulusCount = previewSettings.conditions.length * previewSettings.scoredTrialsPerCondition;
const taskDurationMs = stimulusCount * (previewSettings.stimulusDurationMs + previewSettings.responseWindowMs) +
  Math.max(0, stimulusCount - 1) * previewSettings.interTrialIntervalMs;

export const saatProtocol = {
  ...previewSettings,
  // Derived centrally from the configured stimulus/response windows and the
  // inter-stimulus gaps. Replace only when an approved duration is supplied.
  taskDurationMs,
  taskDurationSource: "derived_from_configured_preview_schedule",
};

export const isSaatProtocolConfigured =
  Number.isInteger(saatProtocol.scoredTrialsPerCondition) && saatProtocol.scoredTrialsPerCondition > 0 &&
  Number.isFinite(saatProtocol.stimulusDurationMs) && saatProtocol.stimulusDurationMs > 0 &&
  Number.isFinite(saatProtocol.interTrialIntervalMs) && saatProtocol.interTrialIntervalMs >= 0 &&
  Number.isFinite(saatProtocol.responseWindowMs) && saatProtocol.responseWindowMs >= 0 &&
  Number.isFinite(saatProtocol.targetProbability) && saatProtocol.targetProbability >= 0 && saatProtocol.targetProbability <= 1 &&
  Array.isArray(saatProtocol.conditions) && saatProtocol.conditions.length > 0;

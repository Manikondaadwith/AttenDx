import { isSaatProtocolConfigured, saatProtocol } from "../config/saatProtocol.js";

const epochFromMonotonic = (value) => performance.timeOrigin + value;

// All stimulus and response timing lives here, outside React's render cycle.
export class SaatTaskController {
  constructor({
    onStimulus,
    onStimulusOffset,
    onEvent,
    onProgress,
    onPause,
    onComplete,
    clock = () => performance.now(),
    schedule = (callback, delay) => globalThis.setTimeout(callback, delay),
    cancel = (timer) => globalThis.clearTimeout(timer),
  } = {}) {
    this.onStimulus = onStimulus;
    this.onStimulusOffset = onStimulusOffset;
    this.onEvent = onEvent;
    this.onProgress = onProgress;
    this.onPause = onPause;
    this.onComplete = onComplete;
    this.clock = clock;
    this.schedule = schedule;
    this.cancel = cancel;
    this.events = [];
    this.timers = new Set();
    this.running = false;
    this.completed = false;
    this.index = 0;
    this.current = null;
    this.startedAt = null;
    this.pausedAt = null;
    this.positionSequence = [];
    this.lastLocation = null;
  }

  get eventCount() {
    return saatProtocol.conditions.length * saatProtocol.scoredTrialsPerCondition;
  }

  start(participantId, assessmentId) {
    if (!isSaatProtocolConfigured) throw new Error("SAAT protocol settings are incomplete.");
    if (this.running) return;
    this.participantId = participantId;
    this.assessmentId = assessmentId;
    this.events = [];
    this.index = 0;
    this.current = null;
    this.completed = false;
    this.startedAt = this.clock();
    this.pausedAt = null;
    this.positionSequence = this.makePositionSequence();
    this.lastLocation = null;
    this.running = true;
    this.presentNext();
  }

  makePositionSequence() {
    return saatProtocol.conditions.flatMap(() => {
      const upperCount = Math.round(saatProtocol.scoredTrialsPerCondition * saatProtocol.targetProbability);
      const sequence = [
        ...Array(upperCount).fill("upper"),
        ...Array(saatProtocol.scoredTrialsPerCondition - upperCount).fill("lower"),
      ];
      // Shuffle each configured condition independently so each condition
      // retains its configured target proportion.
      for (let index = sequence.length - 1; index > 0; index -= 1) {
        const other = Math.floor(Math.random() * (index + 1));
        [sequence[index], sequence[other]] = [sequence[other], sequence[index]];
      }
      return sequence;
    });
  }

  addTimer(callback, delay) {
    const timer = this.schedule(() => {
      this.timers.delete(timer);
      callback();
    }, delay);
    this.timers.add(timer);
    return timer;
  }

  clearTimers() {
    this.timers.forEach((timer) => this.cancel(timer));
    this.timers.clear();
  }

  presentNext() {
    if (!this.running) return;
    if (this.index >= this.eventCount) {
      this.complete();
      return;
    }

    const onset = this.clock();
    const position = this.positionSequence[this.index];
    const stimulusId = `${this.assessmentId}-signal-${String(this.index + 1).padStart(3, "0")}`;
    const conditionIndex = Math.floor(this.index / saatProtocol.scoredTrialsPerCondition);
    let location;
    for (let attempt = 0; attempt < 8; attempt += 1) {
      location = {
        x_percent: Math.round(18 + Math.random() * 64),
        y_percent: position === "upper"
          ? Math.round(15 + Math.random() * 28)
          : Math.round(57 + Math.random() * 28),
      };
      if (!this.lastLocation || location.x_percent !== this.lastLocation.x_percent ||
          location.y_percent !== this.lastLocation.y_percent) break;
    }
    if (this.lastLocation && location.x_percent === this.lastLocation.x_percent &&
        location.y_percent === this.lastLocation.y_percent) {
      location.x_percent = location.x_percent >= 82 ? 18 : location.x_percent + 1;
    }
    this.lastLocation = location;

    this.current = {
      participant_id: this.participantId,
      assessment_id: this.assessmentId,
      task_version: saatProtocol.version,
      stimulus_id: stimulusId,
      stimulus_index: this.index + 1,
      condition: saatProtocol.conditions[conditionIndex],
      stimulus_type: "spade",
      stimulus_position: position,
      stimulus_location: location,
      stimulus_onset_monotonic_ms: onset,
      stimulus_onset_epoch_ms: epochFromMonotonic(onset),
      stimulus_offset_monotonic_ms: null,
      stimulus_offset_epoch_ms: null,
      response_deadline_monotonic_ms: onset + saatProtocol.stimulusDurationMs + saatProtocol.responseWindowMs,
      response_type: null,
      response_monotonic_ms: null,
      response_epoch_ms: null,
      reaction_time_ms: null,
      outcome: null,
      trial_valid: true,
    };

    this.onStimulus?.({ ...this.current });
    this.addTimer(() => this.offsetCurrentStimulus(), saatProtocol.stimulusDurationMs);
    this.addTimer(() => this.finishCurrentStimulus(), saatProtocol.stimulusDurationMs + saatProtocol.responseWindowMs);
  }

  offsetCurrentStimulus() {
    if (!this.running || !this.current || this.current.stimulus_offset_monotonic_ms !== null) return;
    const offset = this.clock();
    this.current.stimulus_offset_monotonic_ms = offset;
    this.current.stimulus_offset_epoch_ms = epochFromMonotonic(offset);
    this.onStimulusOffset?.({ ...this.current });
  }

  respond(responseType = "space") {
    if (!this.running) return false;
    const responseTime = this.clock();
    const stimulus = this.current;
    const responseIsValid = Boolean(
      stimulus &&
      stimulus.response_type === null &&
      responseTime >= stimulus.stimulus_onset_monotonic_ms &&
      responseTime <= stimulus.response_deadline_monotonic_ms
    );

    if (responseIsValid) {
      stimulus.response_type = responseType;
      stimulus.response_monotonic_ms = responseTime;
      stimulus.response_epoch_ms = epochFromMonotonic(responseTime);
      stimulus.reaction_time_ms = responseTime - stimulus.stimulus_onset_monotonic_ms;
      return true;
    }

    const outsideWindow = {
      participant_id: this.participantId,
      assessment_id: this.assessmentId,
      task_version: saatProtocol.version,
      condition: stimulus?.condition ?? saatProtocol.conditions[Math.min(
        Math.floor(this.index / saatProtocol.scoredTrialsPerCondition),
        saatProtocol.conditions.length - 1,
      )],
      stimulus_id: stimulus?.stimulus_id ?? null,
      event_type: !stimulus
        ? "response_without_stimulus"
        : stimulus.response_type !== null
          ? "unexpected_additional_response"
          : "response_after_window",
      response_type: responseType,
      response_monotonic_ms: responseTime,
      response_epoch_ms: epochFromMonotonic(responseTime),
      reaction_time_ms: null,
      outcome: "false_alarm",
      trial_valid: true,
    };
    this.events.push(outsideWindow);
    this.onEvent?.({ ...outsideWindow });
    return true;
  }

  finishCurrentStimulus() {
    if (!this.running || !this.current) return;
    this.offsetCurrentStimulus();
    const stimulus = this.current;
    const target = stimulus.stimulus_position === "upper";
    const responded = stimulus.response_type !== null;
    stimulus.outcome = target
      ? (responded ? "hit" : "omission")
      : (responded ? "false_alarm" : "correct_rejection");

    this.events.push({ ...stimulus });
    this.onEvent?.({ ...stimulus });
    this.current = null;
    this.index += 1;
    this.onProgress?.(this.index / this.eventCount);
    if (this.index >= this.eventCount) {
      this.complete();
      return;
    }
    const cycleDuration = saatProtocol.stimulusDurationMs + saatProtocol.responseWindowMs + saatProtocol.interTrialIntervalMs;
    const scheduledOnset = this.startedAt + this.index * cycleDuration;
    this.addTimer(() => this.presentNext(), Math.max(0, scheduledOnset - this.clock()));
  }

  complete() {
    if (this.completed) return;
    this.clearTimers();
    this.running = false;
    this.completed = true;
    this.onProgress?.(1);
    this.onComplete?.(this.events.slice());
  }

  pause(reason = "visibility_change") {
    if (!this.running) return;
    this.clearTimers();
    if (this.current) {
      this.offsetCurrentStimulus();
      this.current.trial_valid = false;
      this.current.outcome = "interrupted";
      this.current.interruption_reason = reason;
      this.events.push({ ...this.current });
      this.current = null;
      this.index += 1;
    }
    const interruptedAt = this.clock();
    this.pausedAt = interruptedAt;
    this.events.push({
      participant_id: this.participantId,
      assessment_id: this.assessmentId,
      task_version: saatProtocol.version,
      event_type: "interruption",
      event_monotonic_ms: interruptedAt,
      event_epoch_ms: epochFromMonotonic(interruptedAt),
      reason,
      trial_valid: false,
    });
    this.running = false;
    this.onPause?.(this.events.slice());
  }

  resume() {
    if (this.running || this.completed) return;
    if (this.pausedAt !== null) {
      this.startedAt += this.clock() - this.pausedAt;
      this.pausedAt = null;
    }
    this.running = true;
    if (this.index >= this.eventCount) {
      this.complete();
      return;
    }
    const cycleDuration = saatProtocol.stimulusDurationMs + saatProtocol.responseWindowMs + saatProtocol.interTrialIntervalMs;
    const scheduledOnset = this.startedAt + this.index * cycleDuration;
    this.addTimer(() => this.presentNext(), Math.max(0, scheduledOnset - this.clock()));
  }

  stop(reason = "participant_exit") {
    if (this.completed || (!this.running && this.pausedAt === null)) return this.events.slice();
    if (this.running) this.clearTimers();
    if (this.current) {
      this.offsetCurrentStimulus();
      this.current.trial_valid = false;
      this.current.outcome = "interrupted";
      this.current.interruption_reason = reason;
      this.events.push({ ...this.current });
      this.current = null;
    }
    const stoppedAt = this.clock();
    this.events.push({
      participant_id: this.participantId,
      assessment_id: this.assessmentId,
      task_version: saatProtocol.version,
      event_type: "task_ended_early",
      event_monotonic_ms: stoppedAt,
      event_epoch_ms: epochFromMonotonic(stoppedAt),
      reason,
      trial_valid: false,
    });
    this.running = false;
    this.pausedAt = null;
    return this.events.slice();
  }
}

import { useState } from "react";
import { Check } from "lucide-react";
import { deriveCardSortFeatures, deriveFlankerFeatures, summarizeTaskQuality } from "../features/behavioralAssessment.js";

const percent = (value) => value == null ? "Not available" : `${Math.round(value * 100)}%`;
const milliseconds = (value) => value == null ? "Not available" : `${Math.round(value)} ms`;

function Metric({ label, value }) {
  return <div className="behavior-results-metric"><span>{label}</span><strong>{value}</strong></div>;
}

function PairBars({ title, labels, values, format = percent }) {
  const finite = values.filter((value) => Number.isFinite(value));
  const max = format === percent ? 1 : Math.max(1, ...finite);
  return <div className="behavior-results-pair" aria-label={title}>
    <strong>{title}</strong>
    {labels.map((label, index) => {
      const value = values[index];
      return <div className="behavior-results-bar-row" key={label}>
        <span>{label}</span><div className="behavior-results-bar-track"><i style={{ width: `${value == null ? 0 : Math.max(2, Math.min(100, value / max * 100))}%` }} /></div>
        <b>{format(value)}</b>
      </div>;
    })}
  </div>;
}

export default function BehavioralResultsDialog({ record, onRetrySave, onDone, onViewSession, onDownloadReport }) {
  const [reportStatus, setReportStatus] = useState({busy:false, error:""});
  async function downloadReport() {
    setReportStatus({busy:true, error:""});
    try {await onDownloadReport();}
    catch (reason) {setReportStatus({busy:false, error:reason.message}); return;}
    setReportStatus({busy:false, error:""});
  }
  const events = record?.events || [];
  const focusEvents = events.filter((event) => event.task_name === "flanker" && event.is_scored);
  const shiftEvents = events.filter((event) => event.task_name === "card_sort" && event.is_scored);
  const focus = record?.task_summaries?.flanker || deriveFlankerFeatures(focusEvents);
  const shift = record?.task_summaries?.card_sort || deriveCardSortFeatures(shiftEvents);
  const quality = summarizeTaskQuality(events);
  const scored = focusEvents.length + shiftEvents.length;
  const correct = focusEvents.filter((event) => event.is_correct).length + shiftEvents.filter((event) => event.is_correct).length;
  const incorrect = focusEvents.filter((event) => event.response != null && !event.is_correct).length + shiftEvents.filter((event) => event.response != null && !event.is_correct).length;
  const omitted = focusEvents.filter((event) => event.is_omission).length + shiftEvents.filter((event) => event.is_omission).length;
  const focusAligned = focusEvents.filter((event) => event.condition === "congruent");
  const focusConflicting = focusEvents.filter((event) => event.condition === "incongruent");
  const shiftRepeat = shiftEvents.filter((event) => event.trial_type === "repeat");
  const shiftSwitch = shiftEvents.filter((event) => event.trial_type === "switch");
  const errors = [...(focus.attendx_flanker_quality_flags || []), ...(shift.attendx_dccs_quality_flags || [])];
  if (quality.interruption_count) errors.push("The assessment was interrupted.");
  const duration = record?.metadata?.total_duration_ms;
  const elapsed = duration == null ? "Not available" : `${Math.floor(duration / 60000)} min ${Math.round(duration % 60000 / 1000)} sec`;
  return <div className="behavior-results-backdrop" role="presentation">
    <section className="behavior-results-dialog" role="dialog" aria-modal="true" aria-labelledby="behavior-results-title">
      <header><span className="behavior-results-check"><Check size={19}/></span><span className="eyebrow">BEHAVIORAL MEASUREMENTS</span><h1 id="behavior-results-title">Behavioral assessment completed</h1><p>Your Focus and Rule Shift measurements have been recorded.</p></header>
      {record.persistence !== "account_database" && <div className="behavior-results-sync-warning" role="alert">These measurements are saved on this device but have not synced to the account database. {record.persistence_error || "Check the connection and retry the save."}</div>}
      <div className="behavior-results-content">
        <section className="behavior-results-task"><div className="behavior-results-heading"><span>01</span><div><h2>Focus</h2><small>Attention and inhibitory control</small></div></div>
          <div className="behavior-results-metrics"><Metric label="Accuracy" value={percent(focus.attendx_flanker_accuracy_overall)}/><Metric label="Median correct RT" value={milliseconds(focus.attendx_flanker_median_rt_correct_ms)}/><Metric label="Interference RT difference" value={milliseconds(focus.attendx_flanker_congruency_rt_cost_ms)}/><Metric label="Omissions" value={focus.attendx_flanker_omission_count ?? "Not available"}/></div>
          <PairBars title="Accuracy by direction condition" labels={["Aligned-direction trials", "Conflicting-direction trials"]} values={[focus.attendx_flanker_accuracy_congruent, focus.attendx_flanker_accuracy_incongruent]}/>
        </section>
        <section className="behavior-results-task"><div className="behavior-results-heading"><span>02</span><div><h2>Rule Shift</h2><small>Cognitive flexibility and attention</small></div></div>
          <div className="behavior-results-metrics"><Metric label="Overall accuracy" value={percent(shift.attendx_dccs_accuracy_overall)}/><Metric label="Median correct RT" value={milliseconds(shift.attendx_dccs_median_rt_correct_ms)}/><Metric label="Switch RT difference" value={milliseconds(shift.attendx_dccs_switch_cost_ms)}/><Metric label="Perseverative errors" value={shift.attendx_dccs_perseverative_error_count ?? "Not available"}/><Metric label="Omissions" value={shift.attendx_dccs_omission_count ?? "Not available"}/></div>
          <PairBars title="Median correct RT by rule transition" labels={["Rule-repeat trials", "Rule-switch trials"]} values={[shiftRepeat.length ? deriveCardSortFeatures(shiftRepeat).attendx_dccs_median_rt_correct_ms : null, shiftSwitch.length ? deriveCardSortFeatures(shiftSwitch).attendx_dccs_median_rt_correct_ms : null]} format={milliseconds}/>
        </section>
        <section className="behavior-results-session"><h2>Session summary</h2><div className="behavior-results-session-grid"><Metric label="Scored trials" value={scored}/><Metric label="Correct responses" value={correct}/><Metric label="Incorrect responses" value={incorrect}/><Metric label="Omitted responses" value={omitted}/><Metric label="Total elapsed time" value={elapsed}/></div>
          {errors.length > 0 && <p className="behavior-results-warning" role="status">Data quality note: {errors.map((item) => item.replaceAll("_", " ")).join("; ")}</p>}
        </section>
      </div>
      {reportStatus.error && <p role="alert">{reportStatus.error}</p>}
      <footer>{onDownloadReport && record.persistence === "account_database" && <button type="button" className="secondary-button" onClick={downloadReport} disabled={reportStatus.busy}>{reportStatus.busy ? "Preparing PDF…" : "Download cognitive PDF"}</button>}{record.persistence !== "account_database" && <button className="secondary-button" onClick={onRetrySave}>Retry session save</button>}{onViewSession && <button className="secondary-button" onClick={onViewSession}>View participant session</button>}<button className="primary-button" onClick={onDone}>Return to dashboard</button></footer>
    </section>
  </div>;
}

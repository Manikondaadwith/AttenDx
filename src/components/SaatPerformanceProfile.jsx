import { Activity, AlertTriangle } from "lucide-react";

const percent = (value) => value == null ? "Unavailable" : `${(value * 100).toFixed(1)}%`;
const milliseconds = (value) => value == null ? "Unavailable" : `${Math.round(value)} ms`;
const number = (value) => value == null || !Number.isFinite(value) ? "Unavailable" : value.toFixed(2);

function ChartCard({ title, subtitle, children, className = "" }) {
  return <section className={`profile-chart ${className}`}><header><h3>{title}</h3><p>{subtitle}</p></header>{children}</section>;
}

function groupByCondition(events, condition) {
  return events.filter((event) => event.condition === condition && event.stimulus_id && event.trial_valid !== false && ["hit", "omission", "false_alarm", "correct_rejection"].includes(event.outcome))
    .sort((a, b) => a.stimulus_onset_monotonic_ms - b.stimulus_onset_monotonic_ms);
}

function timelineFor(events, features) {
  if (features.descriptiveTotalsAcrossConditions.validTrials < 8) return null;
  const series = Object.keys(features.conditions).map((condition) => {
    const trials = groupByCondition(events, condition);
    if (trials.length < 8) return null;
    const chunks = Array.from({ length: 4 }, (_, index) => {
      const from = Math.floor(index * trials.length / 4);
      const to = Math.floor((index + 1) * trials.length / 4);
      const batch = trials.slice(from, to);
      const targets = batch.filter((trial) => trial.stimulus_position === "upper");
      const nonTargets = batch.filter((trial) => trial.stimulus_position === "lower");
      const hits = targets.filter((trial) => trial.outcome === "hit").length;
      const falseAlarms = nonTargets.filter((trial) => trial.outcome === "false_alarm").length;
      return {
        label: `${index + 1}`,
        count: batch.length,
        hitRate: targets.length ? hits / targets.length : null,
        falseAlarmRate: nonTargets.length ? falseAlarms / nonTargets.length : null,
      };
    });
    return { condition, chunks };
  }).filter(Boolean);
  return series.length ? series : null;
}

function OutcomeChart({ features }) {
  return <div className="outcome-condition-grid">{Object.entries(features.conditions).map(([condition, metrics]) => {
    const rows = [["Hits", metrics.hits, "hit"], ["Omissions", metrics.omissions, "omission"], ["False alarms", metrics.falseAlarms, "false-alarm"], ["Correct rejections", metrics.correctRejections, "rejection"]];
    const max = Math.max(1, ...rows.map((row) => row[1]));
    return <div className="outcome-condition" key={condition}><strong>{condition === "sustained_attention" ? "Sustained attention" : "Inhibitory control"}</strong>{rows.map(([label, count, type]) => <div className="outcome-row" key={label}><span>{label}</span><div className="outcome-track"><i className={`outcome-${type}`} style={{ width: `${count / max * 100}%` }}/></div><b>{count}</b></div>)}</div>;
  })}</div>;
}

function ReactionHistogram({ features }) {
  const conditionSeries = Object.entries(features.conditions).map(([condition, metrics]) => ({ condition, values: metrics.reactionTimesMs }));
  if (!conditionSeries.some(({ values }) => values.length)) return <p className="profile-unavailable">No eligible correct-response reaction times were recorded.</p>;
  return <div className="rt-condition-grid">{conditionSeries.map(({ condition, values }) => {
    if (!values.length) return <div className="rt-condition-empty" key={condition}><strong>{condition === "sustained_attention" ? "Sustained attention" : "Inhibitory control"}</strong><p>No eligible correct-response times.</p></div>;
    const min = Math.min(...values), maxValue = Math.max(...values), count = Math.min(6, Math.max(1, Math.ceil(Math.sqrt(values.length))));
    const width = (maxValue - min) / count || 1;
    const bins = Array.from({ length: count }, (_, index) => ({ start: min + index * width, end: index === count - 1 ? maxValue : min + (index + 1) * width, count: values.filter((value) => value >= min + index * width && (index === count - 1 ? value <= maxValue : value < min + (index + 1) * width)).length }));
    const peak = Math.max(1, ...bins.map((bin) => bin.count));
    return <div key={condition}><strong>{condition === "sustained_attention" ? "Sustained attention" : "Inhibitory control"} · n={values.length}</strong><div className="rt-histogram" role="img" aria-label={`Reaction-time distribution for ${condition}`}>
      {bins.map((bin, index) => <div className="rt-bin" key={index} title={`${Math.round(bin.start)}–${Math.round(bin.end)} ms: ${bin.count} responses`}><i style={{ height: `${Math.max(3, bin.count / peak * 100)}%` }}/><span>{Math.round(bin.start)} ms</span></div>)}
    </div></div>;
  })}</div>;
}

function PerformanceTimeline({ events, features }) {
  const series = timelineFor(events, features);
  if (!series) return <p className="profile-unavailable">A time-course is shown when each condition has enough valid trials. The saved event data is retained for later recalculation.</p>;
  return <div className="timeline-series">{series.map(({ condition, chunks }) => <div className="timeline-condition" key={condition}>
    <strong>{condition === "sustained_attention" ? "Sustained Attention" : "Inhibitory Control"}</strong>
    <div className="timeline-points">{chunks.map((chunk) => <div key={chunk.label} title={`Segment ${chunk.label}, ${chunk.count} valid trials; hit rate ${percent(chunk.hitRate)}, false-alarm rate ${percent(chunk.falseAlarmRate)}`}>
      <i style={{ height: `${chunk.hitRate == null ? 0 : Math.max(4, chunk.hitRate * 100)}%` }}/><span>{chunk.label}</span>
    </div>)}</div><small>Hit rate by equal task-time segment · %</small>
  </div>)}</div>;
}

function ConditionSection({ condition, metrics }) {
  const title = condition === "sustained_attention" ? "Sustained Attention" : "Inhibitory Control";
  return <section className="condition-profile">
    <header><div><span className="profile-kicker">CONDITION</span><h3>{title}</h3></div><span>{metrics.validTrials} valid events</span></header>
    <div className="condition-counts">
      <div><span>Targets</span><strong>{metrics.hits} hits / {metrics.targets}</strong><small>{percent(metrics.hitRate)} hit rate · {metrics.omissions} omissions ({percent(metrics.omissionRate)})</small></div>
      <div><span>Non-targets</span><strong>{metrics.falseAlarms} false alarms / {metrics.nonTargets}</strong><small>{percent(metrics.falseAlarmRate)} false-alarm rate · {metrics.correctRejections} correct rejections ({percent(metrics.correctRejectionRate)})</small></div>
      <div><span>Correct target response time</span><strong>{milliseconds(metrics.medianReactionTimeMs)} median</strong><small>{metrics.reactionTimeCount} responses · mean {milliseconds(metrics.meanReactionTimeMs)} · SD {milliseconds(metrics.reactionTimeStandardDeviationMs)}</small></div>
    </div>
    <div className="condition-dprime"><span>d-prime</span><strong>{number(metrics.signalDetection.dPrime)}</strong><small>Log-linear correction: HR*=(hits+0.5)/(targets+1); FAR*=(false alarms+0.5)/(non-targets+1).</small></div>
    {metrics.signalDetection.criterionUnavailableReason && <p className="profile-note">Response criterion is unavailable: {metrics.signalDetection.criterionUnavailableReason}</p>}
  </section>;
}

export default function SaatPerformanceProfile({ report, onReturn, onGoAnalysis, standalone = true }) {
  const features = report?.saat_features;
  if (!features) return <section className={standalone ? "saat-shell saat-message" : "profile-unavailable-panel"}><h1>SAAT profile unavailable</h1><p>No saved behavioural features are available for this assessment.</p>{standalone && <button className="primary-button" onClick={onReturn}>Return to workspace</button>}</section>;
  const totals = features.descriptiveTotalsAcrossConditions;
  const interpretation = "Behavioural measurements are grouped by task condition below. Counts and rates describe recorded task events and do not form a composite score.";

  const Root = "section";
  return <Root className={`${standalone ? "saat-shell profile-shell" : "embedded-profile"}`}>
    {standalone && <header className="saat-header"><span className="saat-brand"><i/> SAAT PERFORMANCE PROFILE</span><span className="saat-secure">AttenDx</span></header>}
    <div className="profile-page">
      <div className="profile-title-row"><div><span className="eyebrow">BEHAVIOURAL OBSERVATIONS</span><h1>SAAT Performance Profile</h1><p>Behavioural observations from the attention assessment.</p></div><div className="profile-record"><small>Participant ID · {report.participant_id || "Not recorded"}</small><strong>{report.assessment_id}</strong><span>{new Date(report.created_at).toLocaleString()}</span></div></div>

      <section className="profile-summary-strip"><Activity size={18}/><span>{interpretation}</span></section>
      <div className="profile-section-heading"><div><span className="profile-kicker">CONDITION-SPECIFIC OBSERVATIONS</span><h2>Performance by task condition</h2></div><span>Invalid and interrupted events are excluded from denominators.</span></div>
      <div className="condition-profiles">{Object.entries(features.conditions).map(([condition, metrics]) => <ConditionSection key={condition} condition={condition} metrics={metrics}/>)}</div>

      <div className="profile-section-heading"><div><span className="profile-kicker">RECORDED RESPONSES</span><h2>Task performance visualisations</h2></div><span>Charts use saved event data and extracted features.</span></div>
      <div className="profile-chart-grid">
        <ChartCard title="Outcome distribution by condition" subtitle="Raw counts; conditions are kept separate"><OutcomeChart features={features}/></ChartCard>
        <ChartCard title="Reaction-time distribution" subtitle="Correct target responses · milliseconds · grouped by condition"><ReactionHistogram features={features}/></ChartCard>
        <ChartCard title="Performance over time" subtitle="Condition-specific hit rate, divided into equal task-time segments"><PerformanceTimeline events={report.saat_events || []} features={features}/></ChartCard>
      </div>

      <p className="profile-disclaimer">These measurements describe performance during this behavioural task. They are not an independent diagnosis of ADHD and should not be interpreted in isolation.</p>
      <p className="profile-local-note">{report.persistence === "browser_local_prototype" ? "This report is saved in this browser only and is not shared across users or devices." : ""} Feature extraction {features.featureSchemaVersion} · Task {report.task_version} · Protocol {report.protocol_status}.</p>
      {report.saat_events?.some((event) => event.event_type === "interruption" || event.trial_valid === false) && <p className="profile-warning"><AlertTriangle size={15}/> Interrupted or invalid events were preserved and excluded from scored denominators.</p>}
      <div className="profile-footer"><span>Selected for model inference: {report.selected_modalities?.length ? report.selected_modalities.join(", ") : "None — no compatible trained model is configured."}</span>{standalone && <button className="primary-button" onClick={onGoAnalysis}>Go To Analysis</button>}</div>
    </div>
  </Root>;
}

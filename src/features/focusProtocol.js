import { makeCardSortTrials, makeFlankerTrials, seededRandom, deriveCardSortFeatures, deriveFlankerFeatures } from "./behavioralAssessment.js";
import { extractSaatFeatures } from "./saatFeatures.js";

export const FOCUS_VERSION = "attendx-focus-exploratory-v1";
export const SHORT_FOCUS_VERSION = "attendx-focus-short-v2";
export const RESEARCH_FOCUS_VERSION = "attendx-focus-research-v3";
export const SHORT_COUNTS = [40,12,12];
export const SHORT_BOUNDARIES = SHORT_COUNTS.map((_,i)=>SHORT_COUNTS.slice(0,i+1).reduce((sum,count)=>sum+count,0));
export const completedFocusTasks = (completedTrials,version=SHORT_FOCUS_VERSION) =>
  (version===RESEARCH_FOCUS_VERSION?[80,100,130]:SHORT_BOUNDARIES).filter(boundary=>completedTrials>=boundary).length;

// The original HBN exports support the direction and basic step sizes. A
// bounded one-step staircase is used here as an explicitly experimental variant.
export function researchSaatWindow(events,trial) {
  if(trial.trial_index===1)return 600;
  const previous=events.at(-1);
  if(previous?.condition!==trial.condition)return 600;
  const step={hit:-10,omission:40,false_alarm:40,correct_rejection:0}[previous.outcome]||0;
  return Math.min(1500,Math.max(250,previous.response_window_ms+step));
}
export const TASKS = [
  { key:"saat", label:"Attention", fixation:200, window:1000, display:650 },
  { key:"flanker", label:"Focus", fixation:500, window:5000, gap:180 },
  { key:"card_sort", label:"Flexibility", fixation:500, window:5000, gap:180 },
];

export function focusPlans(seed, version=FOCUS_VERSION) {
  const short=version===SHORT_FOCUS_VERSION;
  const random=seededRandom(seed);
  const attention=[["sustained_attention",short?14:28],["inhibitory_control",short?6:12]].flatMap(([condition,targetCount])=>{
    const positions=Array.from({length:short?20:40},(_,i)=>i<targetCount?"upper":"lower");
    for (let i=positions.length-1;i>0;i--) {
      const j=Math.floor(random()*(i+1));
      [positions[i],positions[j]]=[positions[j],positions[i]];
    }
    return positions.map((stimulus_position,i)=>({condition,stimulus_position,
      target:stimulus_position==="upper",trial_index:i+1,stimulus_id:`saat-${condition}-${i+1}`}));
  });
  return [attention,makeFlankerTrials(seed+1,short?3:5),makeCardSortTrials(seed+2,short?12:version===RESEARCH_FOCUS_VERSION?30:16,short||version===RESEARCH_FOCUS_VERSION)];
}

export function focusEvent(task, trial, onset, response, invalid=false, version=FOCUS_VERSION) {
  const value=response?.value ?? null;
  const expected=task.key==="saat" ? (trial.target?"respond":null)
    : task.key==="flanker" ? trial.target_direction : trial.correct_target;
  const rt=response ? response.at-onset : null;
  const outcome=task.key==="saat" ? (invalid?"interrupted":trial.target ? (value?"hit":"omission")
    : value?"false_alarm":"correct_rejection") : undefined;
  return {...trial,task_name:task.key,task_version:version,
    stimulus_onset_monotonic_ms:onset,response_window_ms:task.window,stimulus_duration_ms:task.display ? Math.min(task.display,task.window) : (rt ?? task.window),
    response:value,response_type:response?.method ?? null,response_monotonic_ms:response?.at ?? null,
    expected_response:expected,reaction_time_ms:rt,is_correct:invalid?null:value===expected,
    is_scored:!invalid,is_practice:false,is_omission:!invalid && value===null && expected!==null,is_timeout:!invalid && value===null,
    trial_valid:!invalid, timing_quality:invalid?"interrupted":"valid",outcome};
}

export function summarizeFocus(events, version=FOCUS_VERSION) {
  const valid=events.filter(event=>event.trial_valid);
  const saat=extractSaatFeatures(valid.filter(event=>event.task_name==="saat"));
  return {
    events, protocol_version:version,
    task_summaries:{
      saat:{ conditions:saat.conditions, totals:saat.descriptiveTotalsAcrossConditions },
      flanker:deriveFlankerFeatures(valid.filter(event=>event.task_name==="flanker")),
      card_sort:deriveCardSortFeatures(valid.filter(event=>event.task_name==="card_sort")),
    },
    metadata:{valid_trials:valid.length,interrupted_trials:events.length-valid.length,
      model_compatible:false, scoring:"descriptive", response_times:"browser_monotonic_ms"},
  };
}

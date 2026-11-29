import { EEG_BANDS, CONDITION_NAMES, eegExplanation } from "../pages/eegPresentation.js";
import { nearbyEffects, locationLabel, effectMagnitude, TISSUES } from "../pages/mriPresentation.js";

const fmt=(n,d=3)=>Number.isFinite(n)?n.toFixed(d):"not measured";
const pct=n=>Number.isFinite(n)?`${(100*n).toFixed(1)}%`:"not measured";
const title=s=>s[0].toUpperCase()+s.slice(1);
const signed=(n,d=3)=>Number.isFinite(n)?`${n>=0?"+":""}${n.toFixed(d)}`:"not measured";
const direction=n=>n>0?"toward":n<0?"away from":"neither toward nor away from";

// All statements are based on this saved report or its authenticated visual summaries.
// No demographic norms, clinical cutoffs, external AI calls or guessed values.
export function explainReport(report, eeg=null, mri=null){
  if(report?.report_type!=="amfn_model3" || report.inference_status!=="completed")return "This report contains descriptive measurements. No completed multimodal model classification is available.";
  const lines=[];
  const decision=report.decision==="ADHD"?"The model classified this analysis as an ADHD-associated pattern":report.decision==="NoDX"?"The model classified this analysis as a pattern not associated with ADHD (NoDX class)":"The classification is unavailable";
  let overview=decision+".";
  if(Number.isFinite(report.score)&&Number.isFinite(report.threshold)){
    const margin=report.score-report.threshold;
    overview+=` The model score was **${fmt(report.score)}** against a decision threshold of **${fmt(report.threshold,6)}**${Math.abs(margin)>1e-9?`, ${fmt(Math.abs(margin))} ${margin>0?"above":"below"} the cutoff`:`, at the cutoff`}. This is a model output, not a personal probability of ADHD.`;
  }
  lines.push("**Combined classification**\n\n"+overview);
  const contributions=Object.entries(report.contributions?.values??{}).filter(([k,v])=>["eeg","mri","cognition"].includes(k)&&Number.isFinite(v)).sort((a,b)=>Math.abs(b[1])-Math.abs(a[1]));
  if(contributions.length){
    const names={eeg:"EEG",mri:"MRI",cognition:"Cognition"};
    const [key,value]=contributions[0];
    lines.push("**What influenced the combined score**\n\n"+contributions.map(([k,v])=>`${names[k]} ${signed(v)}`).join(" · ")+` (calibrated log-odds relative to the development reference). ${value!==0?`${names[key]} had the largest absolute contribution among the available modalities, shifting the score ${direction(value)} the ADHD-associated pattern.`:"The available modality contributions are zero."} These are model effects, not causes or diagnostic findings.`);
  }
  const eegLines=[];
  const ec=report.scientific_qc?.eeg?.eyes_closed_clean_seconds;
  if(Number.isFinite(ec))eegLines.push(`The eyes-closed segment contains ${fmt(ec,1)} seconds of clean EEG used for feature extraction.`);
  for(const condition of ["EC","EO"]){
    const values=EEG_BANDS.map(b=>[b,eeg?.summary?.[condition]?.[b]?.relative]).filter(([,v])=>Number.isFinite(v)&&v>=0&&v<=1);
    if(values.length){
      const [band,value]=[...values].sort((a,b)=>b[1]-a[1])[0];
      eegLines.push(`${CONDITION_NAMES[condition]}: ${values.map(([b,v])=>`${title(b)} ${pct(v)}`).join(", ")}. ${values.length>1?`${title(band)} had the largest measured relative power (${pct(value)}) of the displayed bands.`:""}`.trim());
    }
  }
  const patterns=eegExplanation(report.eeg_sensitivity).patterns;
  if(patterns.length){
    eegLines.push(`The strongest stored EEG feature-omission effect was **${patterns[0].label}** (${signed(patterns[0].delta)}), shifting the model ${direction(patterns[0].delta)} the ADHD-associated pattern. ${patterns.slice(1).map(p=>`${p.label} (${signed(p.delta)}) shifted it ${direction(p.delta)} that pattern.`).join(" ")} These effects are not measurements of abnormality.`);
  }
  if(!eeg?.summary && report.visualizations?.eeg)eegLines.push("The stored scalp/band-power summary could not be retrieved for this explanation; the report can retry loading it.");
  if(eegLines.length)lines.push("**EEG — electrical activity**\n\n"+eegLines.join("\n\n"));
  const mriLines=[];
  const composition=report.visualizations?.mri_composition;
  const total=Number.isFinite(composition?.tiv_cm3)?composition.tiv_cm3:report.scientific_qc?.mri?.tiv_cm3;
  if(Number.isFinite(total)&&total>0)mriLines.push(`Total intracranial volume: **${fmt(total,1)} cm³**.`);
  const tissues=TISSUES.map(({key,label})=>[label,composition?.volumes_cm3?.[key]]).filter(([,v])=>Number.isFinite(v)&&v>=0);
  if(tissues.length)mriLines.push("Measured tissue volumes: "+tissues.map(([k,v])=>`${k} ${fmt(v,1)} cm³${Number.isFinite(total)&&total>0?` (${pct(v/total)})`:""}`).join("; ")+". These describe the scan, not deviation from a clinical reference.");
  const effects=nearbyEffects(mri?.features);
  if(effects.length){
    const first=effects[0];
    mriLines.push(`The strongest mapped structural model effect was at ${locationLabel(first)} (${effectMagnitude(first.effect)} MRI branch score difference), shifting that branch ${direction(first.effect)} the ADHD-associated pattern. This is a model feature effect, not a lesion or clinical abnormality.`);
  }else if(report.visualizations?.mri?.gray?.influence)mriLines.push("The structural influence summary could not be retrieved for this explanation.");
  if(mriLines.length)lines.push("**MRI — brain structure**\n\n"+mriLines.join("\n\n"));
  const cog=report.cognition??{}, tasks=[];
  for(const [key,label] of [["sustained","Sustained attention"],["impulsive","Inhibitory control"]]){
    const a=cog.attention?.[key];if(!a)continue;
    let interpretation=`${label}: target hit rate ${pct(a.hit_rate)}, false alarms ${pct(a.false_alarm_rate)}.`;
    if(a.hit_rate===0)interpretation+=" No targets were correctly answered, so a median hit time cannot be calculated. A low false-alarm rate in this situation does not demonstrate good response control.";
    else if(Number.isFinite(a.median_reaction_time))interpretation+=` Median correct-hit time: ${fmt(a.median_reaction_time,0)} ${cog.time_unit||"recorded units"}.`;
    else interpretation+=" Correct-hit response time was not measured.";
    tasks.push(interpretation);
  }
  for(const [key,label,meaning] of [["focus","Focus","correct choices during the focus task"],["flexibility","Flexibility","correct choices during the rule-switching task"]]){
    const m=cog[key]?.metrics;if(!Array.isArray(m))continue;
    const accuracy=m.find(([k])=>k==="Accuracy")?.[1];
    if(accuracy!=null)tasks.push(`${label}: **${accuracy} accuracy** — the proportion of ${meaning}. ${report.experimental_demo?"The browser score is an experimental task-derived input, not a standardized clinical score.":""}`.trim());
  }
  if(tasks.length)lines.push("**Cognitive performance**\n\n"+tasks.join("\n\n")+"\n\nThese results reflect this attempt. Skipped, random or interrupted responses limit interpretation; they should not be treated as evidence of a cognitive disorder.");
  lines.push("**Overall interpretation**\n\nThe frozen model combines the available EEG, MRI and cognitive inputs rather than diagnosing from a single measurement. "+(report.experimental_demo?"This run uses experimental browser-derived cognitive inputs; it is not evidence of clinically validated performance. ":"")+"Use the report as a research result, not a diagnosis.");
  return lines.join("\n\n");
}

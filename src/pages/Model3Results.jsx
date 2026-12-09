import ReportDeliveryNote from "../components/ReportDeliveryNote.jsx";
import { Activity, Brain, Download, Layers } from "lucide-react";
import "./model3Results.css";
import EEGResults from "./EEGResults.jsx";
import MRIResults from "./MRIResults.jsx";

const names = {eeg:"EEG",mri:"MRI",cognition:"Cognition"};
const fmt = (value,digits=2) => Number.isFinite(value) ? value.toFixed(digits) : "Unavailable";
const percent = value => Number.isFinite(value) ? `${(100*value).toFixed(1)}%` : "Unavailable";
function Cognitive({cognition={}}) {
  const attentionMetrics=Object.entries({"Sustained attention":cognition.attention?.sustained,"Inhibitory control":cognition.attention?.impulsive}).flatMap(([label,a])=>a?[[`${label} · hit rate`,percent(a.hit_rate)],[`${label} · false-alarm rate`,percent(a.false_alarm_rate)],[`${label} · median hit time`,Number.isFinite(a.median_reaction_time)?`${fmt(a.median_reaction_time,0)} ${cognition.time_unit||""}`:"Not measured"]]:[]);
  const entries=[["Attention",Activity,attentionMetrics],
    ["Focus",Brain,cognition.focus?.metrics||[]],["Flexibility",Layers,cognition.flexibility?.metrics||[]]];
  return <div className="m3-cognitive">{entries.map(([name,Icon,metrics])=><article className="m3-panel" key={name}><Icon size={22}/><h3>{name}</h3>
    {metrics.length?<dl>{metrics.map(([label,value])=><div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>:<p className="m3-caption">Detailed performance measurements are unavailable.</p>}
    {name==="Attention"&&metrics.some(([,v])=>v==="Not measured")&&<p className="m3-caption">No correct target responses for the unmeasured condition.</p>}
  </article>)}</div>;
}

function Influence({data}) {
  const maximum=Math.max(...Object.values(data.values).map(Math.abs),1e-10);
  return <article className="m3-panel"><h3>What influenced this result?</h3>
    <div className="m3-influence-labels"><span>Away from ADHD pattern</span><span>Toward ADHD pattern</span></div>
    {Object.entries(data.values).map(([key,value])=><div className="m3-influence" key={key}>
      <span>{names[key]}</span><div><i data-positive={value>=0} style={{width:`${50*Math.abs(value)/maximum}%`}}/></div><strong title={data.unit}>{value>=0?"+":""}{fmt(value,3)}</strong>
    </div>)}
    <p className="m3-caption">Difference from the development reference in {data.unit}.</p><details className="m3-caption"><summary>About this comparison</summary>{data.reference}. The three differences reconstruct the combined model output relative to this reference.</details>
  </article>;
}

export default function Model3Results({item,download,downloading,downloadError,preview=false,loader,onBack,downloadCognitive,cognitiveDownloading=false,downloadPending=false,showMissingCognitive=false}) {
  // ATTENDX_REVIEWER_DEMO_V1
  const report=item.report, id=item.report_id||item.id;
  const experimental=report.experimental_demo===true;
  return <div className="m3-report">
    {preview&&<div className="m3-preview" role="status">Development preview · Illustrative measurements and model output</div>}
    <header className="m3-page-head"><div><p className="m3-kicker">AttenDx research report</p><h1>Analysis results</h1><p>{item.assessment_id} · {new Date(item.created_at).toLocaleDateString()}</p></div>
      <button className="secondary-button" disabled={downloading || downloadPending} onClick={download}><Download size={16}/>{downloading?"Preparing…":preview?"Print preview PDF":"Download multimodal PDF"}</button></header>
    {!preview && <ReportDeliveryNote item={item}/>}
    {downloadError&&<p role="alert">{downloadError}</p>}
    <nav className="m3-nav" aria-label="Report sections">{["Overview","EEG","MRI","Cognition"].map(name=><a key={name} href={`#m3-${name.toLowerCase()}`}>{name}</a>)}</nav>
    <section className="m3-section" id="m3-overview">
      <div className="m3-result">
        <p className="m3-kicker">{preview?"Illustrative model output":"Combined classification"}</p><h2>{report.decision==="ADHD"?"ADHD pattern identified.":report.decision==="NoDX"?"ADHD pattern not identified.":"Classification unavailable."}</h2>
        <div className="m3-scale" aria-label={`${preview?"Illustrative":"Research"} model score ${fmt(report.score,3)}; threshold ${fmt(report.threshold,6)}`}><div/>
          <i style={{left:`${100*report.score}%`}}/><b style={{left:`${100*report.threshold}%`}}/></div>
        <div className="m3-scale-values"><span>{preview?"Illustrative score":"Model score"} <strong>{fmt(report.score,3)}</strong></span><span>Decision threshold <strong>{fmt(report.threshold,6)}</strong></span></div>
        <p className="m3-caption">The model score is compared with the frozen decision threshold; it is not a personal probability of ADHD. {experimental ? "Uses experimental cognitive inputs. " : ""}Research use only.</p>
      </div>
      {report.contributions&&<Influence data={report.contributions}/>}
    </section>
    <EEGResults key={`eeg:${id}`} id={id} loader={loader} visual={report.visualizations?.eeg} sensitivity={report.eeg_sensitivity}/>
    <MRIResults key={`mri:${id}`} id={id} loader={loader} preview={preview} spec={report.visualizations?.mri}
      composition={report.visualizations?.mri_composition} tiv={report.scientific_qc?.mri?.tiv_cm3}/>
    <section className="m3-section" id="m3-cognition"><h2>Cognitive performance</h2>
      {report.behavior_score_provenance?.kind === "owner_attested_unverified" && <p className="m3-caption">{report.cognition?.provenance}</p>}
      <Cognitive cognition={report.cognition}/>
      {downloadCognitive ? <button className="secondary-button" disabled={downloadPending} onClick={downloadCognitive}><Download size={16}/>{cognitiveDownloading ? "Preparing cognitive PDF…" : "Download cognitive PDF"}</button> : showMissingCognitive && <p className="m3-caption">No cognitive PDF is available for this saved report.</p>}
    </section>
    {onBack&&<button className="secondary-button" onClick={onBack}>Analysis history</button>}
  </div>;
}

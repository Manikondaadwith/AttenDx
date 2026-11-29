import { useState } from "react";
import { Activity, ArrowDown, ArrowLeft, ArrowRight, Brain, ClipboardList, Printer } from "lucide-react";
import { candidates, cohorts, modelDescriptions, selectedResearchModel as model } from "../config/evidence.js";
import "./public-research-tokens.css";
import "./public-research-brief.css";

const streams = [
  { key: "eeg", label: "Resting-state EEG", icon: Activity },
  { key: "mri", label: "Structural MRI", icon: Brain },
  { key: "behavior", label: "Cognitive measures", icon: ClipboardList },
];
const metrics = { AUC: "ROC-AUC", PR_AUC: "Average precision", ACC: "Accuracy", BA: "Balanced accuracy", SENS: "Sensitivity", SPEC: "Specificity", F1: "ADHD F1", MACRO_F1: "Macro-F1" };
const fixed = value => value.toFixed(2);
const percent = value => `${fixed(value * 100)}%`;

function ConfusionMatrix({ cohortKey, evidence, publicBrief = false }) {
  const cohort = cohorts[cohortKey];
  return <table className="ev-matrix">
    <caption>{cohort.label} · {cohort.adhd + cohort.nodx} participants</caption>
    <thead><tr><th scope="col">{publicBrief ? "Observed class" : "Observed"}</th><th scope="col">Predicted ADHD</th><th scope="col">Predicted NoDX</th></tr></thead>
    <tbody>
      <tr><th scope="row">ADHD ({cohort.adhd})</th><td>{evidence.TP}{publicBrief && <small className="ad-matrix-match">Correct</small>}</td><td>{evidence.FN}{publicBrief && <small className="ad-matrix-miss">Incorrect</small>}</td></tr>
      <tr><th scope="row">NoDX ({cohort.nodx})</th><td>{evidence.FP}{publicBrief && <small className="ad-matrix-miss">Incorrect</small>}</td><td>{evidence.TN}{publicBrief && <small className="ad-matrix-match">Correct</small>}</td></tr>
    </tbody>
  </table>;
}

export function ResearchEvidence() {
  const [candidate, setCandidate] = useState(candidates[0]);
  const [selected, setSelected] = useState("eeg");
  const stream = streams.find(item => item.key === selected);
  const classifiers = [candidate[selected]].flat();
  return <>
    <section className="ev-section" aria-labelledby="ev-pathway">
      <div className="ev-section-head"><div><p className="ev-kicker">Model architecture</p><h2 id="ev-pathway">How the evidence comes together</h2></div>
        <label>Research candidate <select value={candidate.id} onChange={event => setCandidate(candidates.find(item => item.id === event.target.value))}>
          {candidates.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
        </select></label></div>
      <div className="ev-streams" aria-label="Explore model inputs">
        {streams.map(({ key, label, icon: Icon }) => <button type="button" key={key} aria-pressed={selected === key} onClick={() => setSelected(key)}><Icon size={22}/><span>{label}</span><strong>{[candidate[key]].flat().join(" + ")}</strong></button>)}
      </div>
      <div className="ev-connector" aria-hidden="true"><i/><i/><i/></div>
      <div className="ev-fusion"><ArrowDown size={18}/><strong>{candidate.method === "MEAN" ? "Equal-mean fusion" : "Shrinkage-weighted fusion"}</strong><span>→</span><span>Standardization → calibration → {candidate.policy} threshold</span></div>
      <div className="ev-annotation" aria-live="polite"><h3>{stream.label}</h3>{classifiers.map(id => <p key={id}><strong>{id}</strong> {modelDescriptions[id]}</p>)}
        {selected === "behavior" && classifiers.length > 1 && <p>The two behavioral classifier scores are averaged before fusion. BEH_E still requires both NIH scores.</p>}
        {selected === "mri" && <p>Metadata includes age, sex, acquisition site and intracranial volume. A structural scan is one part of the model input.</p>}</div>
      <details className="ev-details"><summary>Frozen configuration and decision thresholds</summary>
        <p className="ev-config">{candidate.id}</p>
        <p>Standardized raw cutoff <strong>{candidate.threshold.standardized.toFixed(6)}</strong> · Calibrated study-score cutoff <strong>{candidate.threshold.calibrated.toFixed(6)}</strong></p>
        <p>Thresholds apply to their respective score scales. The historical test used the frozen final ensemble and cutoff. Development classifications used participant-averaged held-out decision margins.</p>
      </details>
    </section>
    <section className="ev-section" aria-labelledby="ev-cohort">
      <p className="ev-kicker">Frozen HBN experiment</p><h2 id="ev-cohort">Cohort evidence</h2>
      <p>The shortlist was informed by historical test results. Fresh participant generalization remains untested. The final cohort excluded 13 development participants for severe EEG feature missingness.</p>
      <table className="ev-metrics"><caption>{candidate.name} · aggregate performance</caption><thead><tr><th scope="col">Metric</th><th scope="col">Development</th><th scope="col">Historical test</th></tr></thead>
        <tbody>{Object.entries(metrics).map(([key, label]) => <tr key={key}><th scope="row">{label}</th>{Object.keys(cohorts).map(split => <td key={split}>{percent(candidate[split][key])}</td>)}</tr>)}</tbody>
      </table>
      <div className="ev-matrices">{Object.keys(cohorts).map(key => <ConfusionMatrix key={key} cohortKey={key} evidence={candidate[key]}/>)}</div>
      <p className="ev-footnote">Source · Ultimate strict-310 experiment, DEV_TEST_COMPARISON.csv. The historical cohort included 11 NoDX participants.</p>
    </section>
  </>;
}

const publicMetrics = [
  ["AUC", "ROC-AUC"], ["PR_AUC", "Average precision"], ["ACC", "Accuracy"], ["BA", "Balanced accuracy"],
  ["SENS", "Sensitivity"], ["SPEC", "Specificity"], ["PRECISION", "Precision"], ["F1", "ADHD F1-score"],
  ["F1_NODX", "NoDX F1-score"], ["MACRO_F1", "Macro-F1"], ["MCC", "Matthews correlation coefficient"],
];
const stages = [
  { title: "EEG Spectral Encoder", icon: Activity, description: "A residual neural network that analyzes 37 eyes-closed EEG spectral features using fitted feature preprocessing and missingness indicators." },
  { title: "Structural MRI Encoder", icon: Brain, description: "A voxel-based structural imaging classifier combining gray-matter representations with demographic and acquisition information." },
  { title: "Cognitive Assessment Ensemble", icon: ClipboardList, description: "An ensemble of behavioral classifiers using attention-task performance and executive-function measures derived from SAAT and NIH Toolbox assessments." },
];

function ModelArchitecture() {
  return <section id="architecture" className="ad-brief-section" aria-labelledby="ad-architecture-title">
    <div className="ad-brief-section-heading"><h2 id="ad-architecture-title">Architecture</h2></div>
    <figure className="ad-architecture">
      <figcaption>AttenDx Multimodal Fusion Network (AMFN)</figcaption>
      <ul className="ad-architecture-streams">
        {stages.map(({title, icon: Icon, description}) => <li key={title}>
          <Icon size={21} aria-hidden="true"/><h3>{title}</h3><p>{description}</p>
        </li>)}
      </ul>
      <div className="ad-architecture-merge" aria-hidden="true"><i/><i/><i/></div>
      <ol className="ad-architecture-path">
        <li><strong>Multimodal Fusion</strong><span>Combines modality-specific predictions using shrinkage-based late fusion, followed by score standardization and calibration.</span></li>
        <li className="ad-path-arrow" aria-hidden="true"><ArrowRight size={18}/></li>
        <li><strong>Research Classification</strong><b>ADHD or NoDX</b><span>The output is a study classification. Clinical diagnosis requires separate evaluation.</span></li>
      </ol>
    </figure>
  </section>;
}

function ModelPerformance() {
  return <section id="performance" className="ad-brief-section" aria-labelledby="ad-performance-title">
    <div className="ad-brief-section-heading"><h2 id="ad-performance-title">Performance</h2></div>
    <table className="ad-performance-table">
      <caption>Historical test cohort · 80 participants</caption>
      <thead><tr><th scope="col">Metric</th><th scope="col">Historical test result</th></tr></thead>
      <tbody>{publicMetrics.map(([key, label]) => <tr key={key} className={["AUC", "BA"].includes(key) ? "ad-primary-metric" : undefined}><th scope="row">{label}</th>
        <td>{key === "MCC" ? model.historical[key].toFixed(4) : percent(model.historical[key])}</td>
      </tr>)}</tbody>
    </table>
    <div className="ad-brief-confusion">
      <h3 className="ad-matrices-title">Confusion matrix</h3>
      <p className="ad-brief-nodx">NoDX refers to participants with no assigned diagnosis.</p>
      <div className="ad-brief-matrices"><ConfusionMatrix cohortKey="historical" evidence={model.historical} publicBrief/></div>
    </div>
  </section>;
}

export default function EvidenceBrief({ onBack, embedded = false }) {
  const Content = embedded ? "div" : "main";
  return <div className="attendx-brief">
    <header className="ad-public-header">
      <button type="button" className="ad-public-brand ad-brand-button" onClick={onBack} aria-label="AttenDx home"><img src="/assets/attendx-logo-symbol.png" alt=""/>AttenDx</button>
      <button className="ad-public-link" type="button" onClick={onBack}><ArrowLeft size={15} aria-hidden="true"/> {embedded ? "Back to workspace" : "Back to sign in"}</button>
    </header>
    <Content className="ad-brief-main">
      <header className="ad-brief-hero">
        <p className="ad-brief-kicker">Research brief · Healthy Brain Network</p>
        <h1>Multimodal ADHD Classification</h1>
        <p>A multimodal research framework combining resting-state EEG, structural MRI and cognitive assessments to investigate ADHD classification.</p>
        <dl className="ad-brief-figures">
          <div><dt>Participants</dt><dd>390</dd></div>
          <div><dt>Modalities</dt><dd>3</dd></div>
          <div><dt>Historical test ROC-AUC</dt><dd>{percent(model.historical.AUC)}</dd></div>
        </dl>
      </header>
      <nav className="ad-brief-nav" aria-label="Research brief sections">
        <a href="#architecture">Architecture</a><a href="#performance">Performance</a><a href="#methodology">Cohort and methodology</a><a href="#limitations">Limitations</a>
        <button type="button" className="ad-public-link" onClick={() => window.print()}><Printer size={16} aria-hidden="true"/> Print brief</button>
      </nav>
      <ModelArchitecture/>
      <ModelPerformance/>
      <section id="methodology" className="ad-brief-section" aria-labelledby="ad-methodology-title">
        <div className="ad-brief-section-heading"><h2 id="ad-methodology-title">Cohort and methodology</h2></div>
        <p>The Healthy Brain Network study evaluated 390 participants, with 310 in development and 80 in historical testing. Thirteen participants were excluded from development for severe EEG feature missingness.</p>
        <p>At the participant level, the study extracted features from resting-state EEG, T1-weighted structural MRI and cognitive assessments. Modality-specific classifiers produced scores that were combined through calibrated late fusion.</p>
      </section>
      <section id="limitations" className="ad-brief-section ad-brief-limitations" aria-labelledby="ad-limitations-title">
        <div className="ad-brief-section-heading"><h2 id="ad-limitations-title">Limitations</h2></div>
        <p>The reported results describe performance on the studied Healthy Brain Network cohort. Historical test results informed architecture finalization, and the limited number of participants with no assigned diagnosis affects the reliability of class-specific estimates. Independent multimodal generalization and clinical validation remain necessary before broader clinical use.</p>
        <p>AttenDx browser tasks provide experimental proxies rather than the original standardized HBN SAAT and NIH Toolbox measurements. Browser-derived results are not independent validation of paper performance. When MRI acquisition category is unavailable, acquisition indicators are set to zero outside the validated acquisition contract. These demonstration inputs and results should be interpreted cautiously.</p>
      </section>
    </Content>
  </div>;
}

import { useEffect, useRef, useState } from "react";
import { Activity, ArrowDown, ArrowLeft, Brain, ClipboardList, Printer, X, ZoomIn } from "lucide-react";
import { cohorts, negativePredictiveValue, researchModelName, researchPaperTitle, selectedResearchModel as model } from "../config/evidence.js";
import "./public-research-tokens.css";
import "./public-research-brief.css";

const modelArchitectureUrl = "/assets/amfn-model-architecture.png";
const architectureAlt = "EEG residual multilayer perceptron, MRI logistic regressions and cognitive classifiers feed EEG, MRI and cognitive scores into shrinkage-weighted late fusion, standardization and sigmoid calibration.";

const streams = [
  { key: "eeg", label: "Resting-state EEG", approach: "Residual multilayer perceptron", icon: Activity,
    description: "The linear skip and nonlinear residual paths take 74 inputs from 37 eyes-closed spectral features and missingness indicators after training-fitted preprocessing." },
  { key: "mri", label: "Structural MRI", approach: "Voxel-based morphometry and logistic regression", icon: Brain,
    description: "Each member blends a regularized metadata-only score (75%) with a joint score (25%) from 256 training-selected gray-matter voxels and six demographic/acquisition covariates." },
  { key: "behavior", label: "Cognitive performance", approach: "Regularized discriminant analysis and logistic regression", icon: ClipboardList,
    description: "Regularized discriminant analysis (RDA) uses five impulsive-attention features plus original NIH Toolbox Flanker and Card Sort scores. Logistic regression uses only the five impulsive-attention features. Their ensemble means are averaged." },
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
  const [selected, setSelected] = useState("eeg");
  const stream = streams.find(item => item.key === selected);
  return <>
    <section className="ev-section" aria-labelledby="ev-pathway">
      <div className="ev-section-head"><div><p className="ev-kicker">{researchModelName}</p><h2 id="ev-pathway">How the evidence comes together</h2></div></div>
      <div className="ev-streams" aria-label="Explore model inputs">
        {streams.map(({ key, label, approach, icon: Icon }) => <button type="button" key={key} aria-pressed={selected === key} onClick={() => setSelected(key)}><Icon size={22}/><span>{label}</span><strong>{approach}</strong></button>)}
      </div>
      <div className="ev-connector" aria-hidden="true"><i/><i/><i/></div>
      <div className="ev-fusion"><ArrowDown size={18}/><strong>Shrinkage-weighted fusion</strong><span>→</span><span>Standardization → calibration → frozen cutoff</span></div>
      <div className="ev-annotation" aria-live="polite"><h3>{stream.label}</h3><p>{stream.description}</p>
        {selected === "behavior" && <p>Browser tasks are experimental proxies, not equivalent to the original research measurements.</p>}
        {selected === "mri" && <p>Metadata includes age, sex, acquisition information and intracranial volume.</p>}</div>
      <details className="ev-details"><summary>Frozen decision thresholds</summary>
        <p>Standardized raw cutoff <strong>{model.threshold.standardized.toFixed(6)}</strong> · Calibrated study-score cutoff <strong>{model.threshold.calibrated.toFixed(6)}</strong></p>
        <p>Thresholds apply to their respective score scales. The historical evaluation used the frozen final ensemble and cutoff. Development classifications used participant-averaged held-out decision margins.</p>
      </details>
    </section>
    <section className="ev-section" aria-labelledby="ev-cohort">
      <p className="ev-kicker">Frozen HBN experiment</p><h2 id="ev-cohort">Cohort evidence</h2>
      <p>Historical evaluation informed model selection. Fresh participant generalization remains untested. The final cohort excluded 13 development participants for severe EEG feature missingness.</p>
      <table className="ev-metrics"><caption>AMFN aggregate performance</caption><thead><tr><th scope="col">Metric</th><th scope="col">Development</th><th scope="col">Historical evaluation</th></tr></thead>
        <tbody>{Object.entries(metrics).map(([key, label]) => <tr key={key}><th scope="row">{label}</th>{Object.keys(cohorts).map(split => <td key={split}>{percent(model[split][key])}</td>)}</tr>)}</tbody>
      </table>
      <div className="ev-matrices">{Object.keys(cohorts).map(key => <ConfusionMatrix key={key} cohortKey={key} evidence={model[key]}/>)}</div>
      <p className="ev-footnote">The historical cohort included 11 NoDX participants.</p>
    </section>
  </>;
}

const publicMetrics = [
  ["AUC", "ROC-AUC"], ["PR_AUC", "Average precision"], ["ACC", "Accuracy"], ["BA", "Balanced accuracy"],
  ["SENS", "Sensitivity"], ["SPEC", "Specificity"], ["PRECISION", "ADHD precision"], ["F1", "ADHD F1-score"],
  ["F1_NODX", "NoDX F1-score"], ["MACRO_F1", "Macro-F1"], ["NPV", "Negative predictive value"], ["MCC", "Matthews correlation coefficient"],
];
function ArchitectureFigure() {
  const dialog = useRef(null);
  const viewport = useRef(null);
  const [fullSize, setFullSize] = useState(false);

  function openFigure() {
    setFullSize(false);
    dialog.current.showModal();
    viewport.current.scrollTo({ top: 0, left: 0 });
  }

  return <figure className="ad-model-figure">
    <button type="button" className="ad-model-preview" onClick={openFigure} aria-label="Enlarge AMFN architecture diagram">
      <img src={modelArchitectureUrl} alt={architectureAlt} width="1500" height="813"/>
    </button>
    <figcaption><span>{researchModelName}</span><button type="button" className="ad-public-link" onClick={openFigure}><ZoomIn size={15} aria-hidden="true"/> Enlarge diagram</button></figcaption>
    <dialog ref={dialog} className="ad-model-dialog" aria-labelledby="ad-model-dialog-title">
      <div className="ad-model-dialog-heading">
        <h3 id="ad-model-dialog-title">AMFN architecture</h3>
        <div className="ad-model-dialog-actions">
          <button type="button" className="ad-public-link" onClick={() => setFullSize(size => !size)}>{fullSize ? "Fit to window" : "Actual size"}</button>
          <a className="ad-public-link" href={modelArchitectureUrl} target="_blank" rel="noreferrer">Open original PNG</a>
          <button type="button" className="ad-model-dialog-close" aria-label="Close diagram" onClick={() => dialog.current.close()}><X size={20} aria-hidden="true"/></button>
        </div>
      </div>
      <div ref={viewport} className="ad-model-viewport" tabIndex={0} role="region" aria-label="Scrollable architecture diagram">
        <img className={fullSize ? "ad-model-actual-size" : undefined} src={modelArchitectureUrl} alt={architectureAlt} width="1500" height="813"/>
      </div>
    </dialog>
  </figure>;
}

function ModelArchitecture() {
  return <section id="architecture" className="ad-brief-section" aria-labelledby="ad-architecture-title">
    <div className="ad-brief-section-heading"><h2 id="ad-architecture-title">Model architecture</h2></div>
    <ArchitectureFigure/>
    <dl className="ad-architecture-streams">
      {streams.map(({label, approach, description}) => <div key={label}>
        <dt>{label}</dt><dd><strong>{approach}.</strong> {description}</dd>
      </div>)}
    </dl>
    <p><strong>Ensemble-based shrinkage-weighted late fusion.</strong> The model averages eight scores for EEG and eight blended scores for MRI. It also averages each behavioral classifier across eight members before pooling the two means. The three modality scores are clipped and combined with learned shrinkage weights. Two frozen score transformations, sigmoid calibration and a fixed decision threshold produce the research classification.</p>
    <details className="ad-brief-details">
      <summary>Evaluation, ensemble fitting and score thresholds</summary>
      <p>The development comparison uses held-out predictions from two repeats of three outer folds. The final eight-member ensemble is fitted separately using two repeats of four stratified folds within development.</p>
      <p>The standardized raw cutoff ({model.threshold.standardized.toFixed(6)}) and calibrated cutoff ({model.threshold.calibrated.toFixed(6)}) are the same decision expressed on different scales.</p>
    </details>
  </section>;
}

function ModelPerformance() {
  return <section id="performance" className="ad-brief-section" aria-labelledby="ad-performance-title">
    <div className="ad-brief-section-heading"><h2 id="ad-performance-title">Performance</h2></div>
    <table className="ad-performance-table">
      <caption>AMFN aggregate performance</caption>
      <thead><tr><th scope="col">Metric</th><th scope="col">Development OOF (n = 310)</th><th scope="col">Historical evaluation (n = 80)</th></tr></thead>
      <tbody>{publicMetrics.map(([key, label]) => <tr key={key} className={["AUC", "BA"].includes(key) ? "ad-primary-metric" : undefined}><th scope="row">{label}</th>
        {Object.keys(cohorts).map(split => <td key={split}>{key === "MCC" ? model[split][key].toFixed(4) : percent(key === "NPV" ? negativePredictiveValue(model[split]) : model[split][key])}</td>)}
      </tr>)}</tbody>
    </table>
    <div className="ad-brief-confusion">
      <h3 className="ad-matrices-title">Confusion matrices</h3>
      <p className="ad-brief-nodx">NoDX refers to participants with no assigned diagnosis.</p>
      <div className="ad-brief-matrices">{Object.keys(cohorts).map(key => <ConfusionMatrix key={key} cohortKey={key} evidence={model[key]} publicBrief/>)}</div>
    </div>
  </section>;
}

export default function EvidenceBrief({ onBack, embedded = false }) {
  useEffect(() => {
    const originalTitle = document.title;
    document.title = `${researchPaperTitle} | AttenDx`;
    return () => { document.title = originalTitle; };
  }, []);
  const Content = embedded ? "div" : "main";
  return <div className="attendx-brief">
    <header className="ad-public-header">
      <button type="button" className="ad-public-brand ad-brand-button" onClick={onBack} aria-label="AttenDx home"><img src="/assets/attendx-logo-symbol.png" alt=""/>AttenDx</button>
      <button className="ad-public-link" type="button" onClick={onBack}><ArrowLeft size={15} aria-hidden="true"/> {embedded ? "Back to workspace" : "Back to sign in"}</button>
    </header>
    <Content className="ad-brief-main">
      <header className="ad-brief-hero">
        <p className="ad-brief-kicker">Research brief · Healthy Brain Network</p>
        <h1>{researchPaperTitle}</h1>
        <p>{researchModelName} combines resting-state EEG, structural MRI and cognitive measurements for research classification.</p>
        <dl className="ad-brief-figures">
          <div><dt>Participants</dt><dd>390</dd></div>
          <div><dt>Modalities</dt><dd>3</dd></div>
          <div><dt>Historical ROC-AUC</dt><dd>{percent(model.historical.AUC)}</dd></div>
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
        <p>The analysis matched 390 Healthy Brain Network participants across the three modalities: 310 in development and 80 in the historical test set. Thirteen participants were excluded from development for severe EEG feature missingness.</p>
        <p>Resting EEG underwent channel screening, artifact removal and condition segmentation before Welch spectral estimation. T1-weighted MRI was processed with DeepMRIPrep, yielding normalized, smoothed gray matter sampled into 224,181 voxel values before feature selection. Original SAAT outcomes and reaction times supplied five impulsive-attention measures with empirical Bayesian shrinkage and age normalization, alongside the two original NIH scores. Data-dependent transformations were fitted only on training data.</p>
      </section>
      <section id="limitations" className="ad-brief-section ad-brief-limitations" aria-labelledby="ad-limitations-title">
        <div className="ad-brief-section-heading"><h2 id="ad-limitations-title">Limitations</h2></div>
        <p>The reported results describe performance on the studied Healthy Brain Network cohort. The historical evaluation informed model selection; it was not independent external validation. Only 11 historical participants had a NoDX label. The outputs are research classifications, not diagnoses.</p>
        <p>AttenDx browser tasks provide experimental proxies rather than the original standardized HBN SAAT and NIH Toolbox measurements. Browser-derived results are not independent validation of paper performance. When MRI acquisition category is unavailable, acquisition indicators are set to zero outside the validated acquisition contract. These demonstration inputs and results should be interpreted cautiously.</p>
      </section>
    </Content>
  </div>;
}

import { useMemo, useState } from "react";
import { BookOpen, CircleHelp, Mail, Search, ShieldCheck } from "lucide-react";

const entries = [
  ["Getting started", "How do I begin an assessment?", "Choose Start analysis or Take assessment from Overview. AttenDx creates an Analysis ID and asks for consent before collecting measurements."],
  ["EEG and MRI uploads", "What do upload statuses mean?", "Uploaded means the file was stored in the analysis. Validation and processing remain pending until the service reports that those steps have completed."],
  ["EEG and MRI uploads", "Where are my files stored?", "Files are associated with the analysis and your account. Uploading a file does not mean its data has been validated or processed."],
  ["Cognitive assessment", "What is included in the behavioral assessment?", "Focus asks you to identify the central arrow direction while ignoring surrounding distractions. Rule Shift asks you to match objects as the sorting rule changes."],
  ["Cognitive assessment", "Can I complete the tasks before uploads are ready?", "Yes. Focus and Rule Shift measurements are saved to their Analysis ID independently of EEG and MRI. They do not create a classification report."],
  ["Analysis History", "Where can I find reports?", "Analysis history lists saved multimodal descriptive reports and completed cognitive assessments with PDFs."],
  ["Analysis", "Why is classification unavailable?", "No compatible trained multimodal model or inference implementation is configured. The application will not generate a classification until one is available."],
  ["Amoeba", "What can Amoeba explain?", "The floating Amoeba panel provides selected workspace guidance. Live AI chat is unavailable."],
  ["Data privacy and limitations", "Does AttenDx diagnose ADHD?", "No. AttenDx task outputs cannot diagnose ADHD and should not be used to guide medical care."],
  ["Data privacy and limitations", "Where are records saved?", "Participant, session, upload metadata, and behavioral task records are stored in the account database. Uploaded file validation and processing states reflect only confirmed service results."],
];
const categories = ["All topics", "Getting started", "EEG and MRI uploads", "Cognitive assessment", "Analysis History", "Analysis", "Amoeba", "Data privacy and limitations"];

export default function Help() {
  const [query, setQuery] = useState("");
  const [category, setCategory] = useState("All topics");
  const questions = useMemo(() => entries.map(([group, question, answer]) => ({ group, question, answer })), []);
  const filtered = questions.filter((item) => (category === "All topics" || item.group === category) && (!query || `${item.group} ${item.question} ${item.answer}`.toLowerCase().includes(query.toLowerCase())));

  return <div className="page-content help-page">
    <section className="panel help-panel"><div className="panel-heading"><div className="action-icon"><CircleHelp size={24}/></div><div><h2>Help & Support</h2><p>Find guidance for the AttenDx research workspace.</p></div></div>
      <div className="help-controls"><label className="help-search"><Search size={17}/><input aria-label="Search help topics" value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search questions and guidance"/></label><div className="help-category-list" aria-label="FAQ categories">{categories.map((item) => <button key={item} className={category === item ? "active" : ""} onClick={() => setCategory(item)}>{item}</button>)}</div></div>
      <div className="faq-list">{filtered.map((item) => <details className="faq-item" key={item.question}><summary><span>{item.question}</span><small>{item.group}</small></summary><p>{item.answer}</p></details>)}</div>
      {!filtered.length && <div className="help-empty"><Search size={20}/><strong>No matching guidance</strong><p>Try a different phrase or choose “All topics”.</p></div>}
    </section>
    <section className="action-grid help-grid"><article className="panel"><BookOpen size={23}/><h3>User guide</h3><p>Use Overview to start an analysis. Continue unfinished work from the relevant workflow in the sidebar.</p></article><article className="panel"><ShieldCheck size={23}/><h3>Privacy and research use</h3><p>Use approved research data and follow your institution’s consent, privacy, and security requirements.</p></article><article className="panel"><Mail size={23}/><h3>Technical support</h3><p>Contact your project supervisor or system administrator for technical assistance.</p></article></section>
  </div>;
}

import { useEffect, useMemo, useRef, useState } from "react";
import { RotateCcw, Send, Square } from "lucide-react";
import { requestScoutChat } from "../api.js";
import { getAssessmentReport } from "../services/assessmentRepository.js";
import { getScoutSuggestions } from "../services/scoutAssessmentContext.js";
import { builtInReply } from "./scoutGuide.js";
import ScoutMarkdown from "./ScoutMarkdown.jsx";

function greeting(report) {
  return report
    ? "Hello, I'm Scout. I can help explain this assessment's saved information and show you how to navigate AttenDx. What would you like to know?"
    : "Hi, I’m Scout. Are you uploading recordings, or trying the behavioral tasks on their own?";
}
function loadMessages(key, report, topics) {
  try { const saved=JSON.parse(sessionStorage.getItem(key)||"null"); if(Array.isArray(saved)&&saved[0]?.role==="assistant") return saved.slice(-16); } catch { /* Start fresh if session data is unavailable. */ }
  return [{role:"assistant",content:topics?.intro || greeting(report)}];
}

function pageSuggestions(page, siteContext) {
  if (page === "New Assessment") {
    let step = "";
    try { step = JSON.parse(siteContext || "{}").current_workflow_step || ""; } catch { /* Use general guidance if page context is unavailable. */ }
    const byStep = {
      participant: ["How do I create a participant?", "What does the participant ID mean?", "Can I use an existing participant?"],
      consent: ["What does the consent step require?", "What happens after consent?", "Why is consent needed before upload?"],
      eeg: ["Which EEG file formats are accepted?", "How do I upload my EEG file?", "What does the EEG check verify?"],
      mri: ["Which MRI file formats are accepted?", "How do I upload the MRI?", "What does the MRI check verify?"],
      behavior: ["What is the Focus task?", "What is the Rule Shift task?", "How are task measurements saved?"],
      review: ["What do I need before running analysis?", "What will the exploratory report contain?", "Does this report diagnose ADHD?"],
    };
    if (byStep[step]) return byStep[step];
  }
  const suggestions = {
    "Account Access": ["How do I create an account?", "Where do I enter the email verification code?", "How do I sign in?"],
    Workspace: ["I have EEG and MRI files", "I only want to try the tasks", "Where is my report PDF?"],
    Dashboard: ["I have EEG and MRI files", "I only want to try the tasks", "Where is my report PDF?"],
    Participants: ["How do I add a participant?", "How do I start a session for this participant?", "What do the session statuses mean?"],
    "Analysis History": ["How do I open a saved report?", "What information is in a report?", "Are earlier reports updated when I rerun analysis?"],
    Analysis: ["What does the EEG timeline show?", "How do I understand the MRI intensity views?", "What do Focus and Rule Shift measure?"],
    "Participant Assessment": ["What does this session status mean?", "How do I continue the assessment?", "Where can I open its analysis report?"],
  };
  return suggestions[page] || ["How do I use this page?", "What should I do next?", "Explain the AttenDx workflow"];
}

export default function ScoutChat({ report=null, page="Workspace", siteContext="AttenDx assessment workspace", conversationKey="attendx:anonymous:global", available=true, topics=null, step=null }) {
  const key=`attendx-scout:${conversationKey}:${report?.assessment_id||report?.id||"workspace"}`;
  const [messages,setMessages]=useState(()=>loadMessages(key,report,topics));
  const [input,setInput]=useState(()=>{try{return sessionStorage.getItem(`${key}:draft`)||"";}catch{return "";}});
  const [pending,setPending]=useState(false);
  const [error,setError]=useState("");
  const messagesRef=useRef(null);
  const composerRef=useRef(null);
  const controllerRef=useRef(null);
  const pendingRef=useRef(false);
  const activeKeyRef=useRef(key);
  activeKeyRef.current=key;
  const suggestions=useMemo(()=>topics?["Explain the EEG timeline","Walk me through the MRI views","Explain my task scores"]:report?getScoutSuggestions(report):pageSuggestions(page,siteContext),[report,page,siteContext,topics]);

  useEffect(()=>{
    setMessages(loadMessages(key,report,topics));
    try{setInput(sessionStorage.getItem(`${key}:draft`)||"");}catch{setInput("");}
    setError("");
  },[key,report?.report_version]);
  useEffect(()=>{if(messagesRef.current)messagesRef.current.scrollTop=messagesRef.current.scrollHeight;},[messages,pending,error]);
  useEffect(()=>{if(composerRef.current){composerRef.current.style.height="auto";composerRef.current.style.height=`${Math.min(composerRef.current.scrollHeight,120)}px`; }},[input]);
  useEffect(()=>()=>controllerRef.current?.abort(),[]);

  function saveMessages(next){setMessages(next);try{sessionStorage.setItem(key,JSON.stringify(next.slice(-16)));}catch{/* In-memory chat remains usable. */}}
  function updateDraft(value){setInput(value);try{sessionStorage.setItem(`${key}:draft`,value);}catch{/* Draft stays in component state. */}}

  async function sendQuestion(question){
    const text=String(question||"").trim();
    if(!text||pendingRef.current)return;
    if(!available) {
      setError("Live Scout is unavailable. This is built-in guidance; try again for a live reply.");
      saveMessages([...messages,{role:"user",content:text},{role:"assistant",content:builtInReply(text,page,step,topics)}].slice(-16));
      updateDraft("");return;
    }
    pendingRef.current=true;setPending(true);setError("");
    const requestKey=key;
    const next=[...messages,{role:"user",content:text}].slice(-16);
    saveMessages(next);updateDraft("");
    const controller=new AbortController();controllerRef.current=controller;
    try{
      const reportId=report?.assessment_id||report?.id;
      const currentReport=reportId?(getAssessmentReport(reportId)||report):report;
      const result=await requestScoutChat({messages:next.filter(message=>message.role!=="assistant"||message.content!==greeting(report)),report:currentReport,siteContext,onChunk:(partial)=>{
        if(activeKeyRef.current===requestKey){const current=[...next,{role:"assistant",content:partial}];setMessages(current);try{sessionStorage.setItem(key,JSON.stringify(current.slice(-16)));}catch{}}
      },signal:controller.signal});
      if(activeKeyRef.current===requestKey)saveMessages([...next,{role:"assistant",content:result.response}].slice(-16));
    }catch(requestError){
      if(activeKeyRef.current!==requestKey)return;
      if(controller.signal.aborted){setError("");}
      else{setError("Scout couldn’t connect. Try your message again in a moment.");}
    }finally{
      if(activeKeyRef.current===requestKey&&controllerRef.current===controller){pendingRef.current=false;setPending(false);controllerRef.current=null;}
    }
  }
  function submit(event){event.preventDefault();sendQuestion(input);}
  function onComposerKeyDown(event){if(event.key==="Enter"&&!event.shiftKey){event.preventDefault();sendQuestion(input);}}
  function stop(){controllerRef.current?.abort();controllerRef.current=null;pendingRef.current=false;setPending(false);}

  return <section className="scout-chat" aria-label="Scout conversation">
    <div className="scout-messages" aria-live="polite" ref={messagesRef}>
      {messages.map((message,index)=><div className={`scout-message ${message.role}`} key={`${message.role}-${index}`}><ScoutMarkdown>{message.content}</ScoutMarkdown></div>)}
      {pending&&<div className="scout-typing" role="status"><span/><span/><span/> Scout is responding…</div>}
      {error&&<div className="scout-error" role="status">{error}{!pending && messages.at(-1)?.role==="user" && <button type="button" onClick={()=>{const question=messages.at(-1).content;setMessages(messages.slice(0,-1));updateDraft(question);setError("");}}>Edit and retry</button>}</div>}
      {messages.length===1&&<div className="scout-suggestions" aria-label="Suggested questions">{suggestions.slice(0,3).map(question=><button key={question} type="button" disabled={pending} onClick={()=>sendQuestion(question)}>{question}</button>)}</div>}

    </div>
    <form className="scout-composer" onSubmit={submit}>
      <textarea ref={composerRef} value={input} onChange={event=>updateDraft(event.target.value)} onKeyDown={onComposerKeyDown} placeholder="Ask Scout about AttenDx…" aria-label="Message Scout" rows={1}/>
      {pending?<button type="button" className="scout-stop-button" onClick={stop} aria-label="Stop generating" title="Stop generating"><Square size={15}/></button>:<button type="submit" disabled={!input.trim()} aria-label="Send message" title="Send message"><Send size={17}/></button>}
    </form>
  </section>;
}

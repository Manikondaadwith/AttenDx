import { ArrowRight, FileText } from "lucide-react";

export function cognitiveHistory(sessions, reports) {
  return sessions.filter(session => session.behavioral?.report_available && (
    session.analysis_type === "cognitive" || (!session.analysis_type && !session.assets?.length &&
      !reports.some(report=>report.assessment_id===session.session_id))
  ));
}

function FusionArt() {
  return <svg className="ad-fusion-art" viewBox="0 0 230 216" fill="none" aria-hidden="true">
    {[0,1,2,3,4,5,6,7,8].map(index=><path key={index} d={`M 0 ${14 + index*23} C 93 ${index*24 - 31}, 103 ${45 + index*15}, 172 105 C 191 106, 210 ${119 - index*4}, 227 ${119 - index*4}`} stroke={index%4===0 ? "#A35430" : "#315B52"} strokeOpacity={.25+index*.04}/>)}
    <circle cx="172" cy="105" r="3.5" fill="#315B52"/>
  </svg>;
}

function TileArt() {
  return <svg className="ad-tile-art" viewBox="0 0 100 100" aria-hidden="true">
    {Array.from({length:16},(_,index)=><rect key={index} x={5+(index%4)*24} y={5+Math.floor(index/4)*24} width="17" height="17" rx="5" fill={[5,10].includes(index)?"#A35430":[2,7,8,13].includes(index)?"#B5C9BC":"#E8EFE9"}/>)}
  </svg>;
}

export function StartButton({ children, onClick, tone = "teal", disabled }) {
  return <button type="button" className={`ad-start-button ad-start-${tone}`} onClick={onClick} disabled={disabled}>{children}<span><ArrowRight size={16} aria-hidden="true"/></span></button>;
}

export function WorkspaceLoading() {
  return <main className="attendx-workspace ad-work-loading" role="status" aria-label="Loading workspace" aria-busy="true">
    <div className="attendx-nav ad-skeleton-side" aria-hidden="true"><i/><i/><i/><i/></div>
    <div className="attendx-workspace-main" aria-hidden="true">
      <div className="ad-topbar"><i/><i/></div>
      <div className="ad-overview">
        <div className="ad-overview-welcome"><i/><i/><i/></div>
        <i className="ad-skeleton-section-label"/>
        <div className="ad-analysis-cards"><div className="ad-choice ad-choice-multi"/><div className="ad-choice ad-choice-cognitive"/></div>
        <div className="ad-recent"><i className="ad-skeleton-section-label"/><i className="ad-skeleton-activity"/></div>
      </div>
    </div>
  </main>;
}

export default function Overview({ name, sessions, reports, start, busy, onHistory, openReport, openCognitive, onReportIntent }) {
  const initial = name?.trim().split(/\s+/u)[0] || "";
  const [first,...rest] = initial;
  const firstName = first ? first.toLocaleUpperCase() + rest.join("") : "";
  const recent = [
    ...reports.filter(report=>report.status==="completed").map(report=>({
      key:report.report_id, id:report.assessment_id, title:"Multimodal analysis", date:report.created_at,
      modalities:"EEG · MRI · Cognition", open:()=>openReport(report.report_id), intent:()=>onReportIntent?.(report.report_id),
    })),
    ...cognitiveHistory(sessions,reports).map(session=>({
      key:session.session_id,id:session.session_id,title:"Cognitive assessment",date:session.behavioral.completed_at,
      modalities:"Cognition",open:()=>openCognitive(session.session_id),
    })),
  ].sort((a,b)=>Date.parse(b.date)-Date.parse(a.date)).slice(0,2);
  return <div className="ad-overview">
    <header className="ad-overview-welcome">
      <p className="ad-work-kicker">Your research workspace</p>
      <h1>{firstName ? <>Welcome back, <bdi>{firstName}</bdi>.</> : "Welcome back."}</h1>
      <p>Choose how you'd like to explore your research.</p>
    </header>
    <section aria-labelledby="ad-begin"><h2 id="ad-begin">Begin an analysis</h2>
      <div className="ad-analysis-cards">
        <article className="ad-choice ad-choice-multi">
          <FusionArt/>
          <div className="ad-choice-copy"><p className="ad-work-kicker">Combined measurements</p><h3>Multimodal analysis</h3>
            <p>Bring different perspectives together in a single research analysis.</p>
            <ul className="ad-modality-labels" aria-label="Modalities"><li>EEG</li><li>MRI</li><li>Cognition</li></ul>
          </div>
          <StartButton onClick={()=>start("multimodal")} disabled={busy}>Start analysis</StartButton>
        </article>
        <article className="ad-choice ad-choice-cognitive">
          <TileArt/>
          <div className="ad-choice-copy"><p className="ad-work-kicker">Standalone task</p><h3>Cognitive assessment</h3>
            <p>Explore attention and response performance.</p><p>No recordings required.</p>
          </div>
          <StartButton tone="outline" onClick={()=>start("cognitive")} disabled={busy}>Take assessment</StartButton>
        </article>
      </div>
    </section>
    <section className="ad-recent" aria-labelledby="ad-recent-title">
      <header><h2 id="ad-recent-title">Your recent activity</h2><button type="button" onClick={onHistory}>View history <ArrowRight size={16}/></button></header>
      {recent.length ? <ul>{recent.map(item=><li key={item.key}><div><strong>{item.title}</strong><small>{item.id} · {item.modalities}</small></div>
        <time dateTime={item.date}>{item.date ? new Date(item.date).toLocaleDateString() : "Date unavailable"}</time>
        <button type="button" onPointerEnter={item.intent} onFocus={item.intent} onClick={item.open}>Report available <ArrowRight size={14}/></button></li>)}</ul>
      : <div className="ad-empty-activity"><span><FileText size={19}/></span><div><strong>Nothing here just yet.</strong><p>Your completed analyses and reports will appear here.</p></div></div>}
    </section>
  </div>;
}

import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { ArrowLeft, ArrowRight, Check, X } from "lucide-react";
import { TOUR_STEPS, moveTour, spotlightRect } from "./workspaceTour.js";
import "./workspace-tour.css";

export default function WorkspaceTour({ page, navigate, onFinish }) {
  const [index, setIndex] = useState(0);
  const [spotlight, setSpotlight] = useState(null);
  const dialog = useRef(null);
  const heading = useRef(null);
  const step = TOUR_STEPS[index];
  const last = index === TOUR_STEPS.length - 1;

  useLayoutEffect(() => {
    const element = dialog.current;
    if (!element.open) element.showModal();
    return () => { if (element.open) element.close(); };
  }, []);

  useEffect(() => {
    if (page !== step.page) navigate(step.page, null, true);
  }, [page, step.page, navigate]);

  useLayoutEffect(() => {
    setSpotlight(null);
    heading.current?.focus({preventScroll:true});
    if (page !== step.page) return;
    let previous = null;
    let frame = 0;
    // Lazy-loaded pages and the Amoeba portal may appear after navigation.
    const measure = () => {
      const element = document.querySelector(step.selector);
      if (element && element !== previous) {
        previous = element;
        const rect = element.getBoundingClientRect();
        if (rect.top < 8 || rect.bottom > window.innerHeight - 8) {
          element.scrollIntoView({block:"center", inline:"nearest", behavior:"instant"});
        }
      }
      const rect = spotlightRect(element?.getBoundingClientRect(), window.innerWidth, window.innerHeight);
      setSpotlight(old => JSON.stringify(old) === JSON.stringify(rect) ? old : rect);
    };
    const schedule = () => {cancelAnimationFrame(frame);frame=requestAnimationFrame(measure);};
    schedule();
    // Allow time for the workspace's short transition and for lazy imports.
    const poll = window.setInterval(schedule, 100);
    const stopPoll = window.setTimeout(() => window.clearInterval(poll), 5000);
    const observer = new MutationObserver(records => {
      if (records.some(record => !dialog.current?.contains(record.target))) schedule();
    });
    observer.observe(document.body,{childList:true,subtree:true});
    window.addEventListener("resize",schedule);
    window.addEventListener("scroll",schedule,true);
    return () => {
      cancelAnimationFrame(frame);window.clearInterval(poll);window.clearTimeout(stopPoll);
      observer.disconnect();window.removeEventListener("resize",schedule);window.removeEventListener("scroll",schedule,true);
    };
  }, [index, page, step.page, step.selector]);

  const panelAtTop = spotlight && spotlight.top + spotlight.height / 2 > window.innerHeight * .55;
  const next = () => last ? onFinish() : setIndex(i=>moveTour(i,1));
  return <dialog ref={dialog} className="ad-tour-dialog" aria-labelledby="ad-tour-title" aria-describedby="ad-tour-description"
    onCancel={event=>{event.preventDefault();onFinish();}}>
    {spotlight ? <div className="ad-tour-spotlight" style={spotlight} aria-hidden="true"/> : <div className="ad-tour-shade" aria-hidden="true"/>}
    <section className={`ad-tour-panel ${panelAtTop ? "ad-tour-top" : "ad-tour-bottom"}`}>
      <header className="ad-tour-header"><span>Quick workspace tour · {index+1}/{TOUR_STEPS.length}</span>
        <button type="button" className="ad-tour-close" aria-label="Skip tour" title="Skip tour" onClick={onFinish}><X size={18}/></button></header>
      <div className="ad-tour-progress" aria-hidden="true">{TOUR_STEPS.map((_,i)=><span key={i} data-filled={i<=index}/>)}</div>
      <h2 id="ad-tour-title" ref={heading} tabIndex={-1}>{step.title}</h2>
      <p id="ad-tour-description">{step.text}</p>
      <footer className="ad-tour-actions">
        <button type="button" className="ad-tour-skip" onClick={onFinish}>Skip tour</button>
        <div><button type="button" className="ad-tour-back" disabled={index===0} onClick={()=>setIndex(i=>moveTour(i,-1))}><ArrowLeft size={16}/> Back</button>
          <button type="button" className="ad-tour-next" onClick={next}>{last?"Finish":"Next"}{last?<Check size={16}/>:<ArrowRight size={16}/>}</button></div>
      </footer>
    </section>
  </dialog>;
}

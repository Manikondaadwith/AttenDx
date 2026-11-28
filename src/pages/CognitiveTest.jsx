import { useEffect, useMemo, useRef, useState } from "react";
import { ArrowLeft, Clock3 } from "lucide-react";
import BehavioralResultsDialog from "../components/BehavioralResultsDialog.jsx";
import { BEHAVIORAL_FEATURE_SCHEMA_VERSION, BEHAVIORAL_TASK_VERSION, deriveCardSortFeatures, deriveFlankerFeatures, makeCardSortTrials, makeFlankerTrials } from "../features/behavioralAssessment.js";
import { hydrateBehavioralSessions, listBehavioralSessions, saveBehavioralSession } from "../services/behavioralAssessmentRepository.js";

const TRIALS = { flanker: 20, card_sort: 16 };
const formatElapsed = (seconds) => `${String(Math.floor(seconds / 60)).padStart(2, "0")}:${String(seconds % 60).padStart(2, "0")}`;
const formatMs = (value) => value == null ? "Not available" : `${Math.round(value)} ms`;

function CardShape({ color, shape, large = false }) {
  return <span className={`cardsort-card ${color} ${large ? "large" : ""}`} aria-label={`${color} ${shape}`}>
    {shape === "circle" ? <i className="shape-circle"/> : <i className="shape-triangle"/>}
  </span>;
}

function CardStimulus({ trial, onSelect, onPointerDown }) {
  return <div className="cardsort-board">
    <div className={`cardsort-rule rule-${trial.current_rule}`}>MATCH BY <strong>{trial.current_rule.toUpperCase()}</strong></div>
    <div className="cardsort-targets">
      <button className="cardsort-choice behavioral-response-button" type="button" data-response="left" aria-label="Select left target, amber circle" onPointerDown={onPointerDown} onClick={() => onSelect("left")}><span className="cardsort-target-label">LEFT</span><CardShape color="amber" shape="circle"/></button>
      <button className="cardsort-choice behavioral-response-button" type="button" data-response="right" aria-label="Select right target, blue triangle" onPointerDown={onPointerDown} onClick={() => onSelect("right")}><span className="cardsort-target-label">RIGHT</span><CardShape color="blue" shape="triangle"/></button>
    </div>
    <div className="cardsort-test-label">TEST CARD</div>
    <CardShape color={trial.stimulus_color} shape={trial.stimulus_shape} large/>
    <p className="cardsort-direction">Choose the matching card.</p>
  </div>;
}

function FlankerStimulus({ trial }) {
  return <div className="flanker-stimuli" aria-label={`Five arrows. The middle arrow points ${trial.target_direction}.`}>
    {Array.from({ length: 5 }, (_, index) => {
      const direction = index === 2 ? trial.target_direction : trial.flanker_direction;
      return <span key={index} className={`flanker-arrow ${direction}`} aria-hidden="true">➜</span>;
    })}
  </div>;
}

function PracticeExample({ task }) {
  const [answer, setAnswer] = useState(null);
  const [active, setActive] = useState(false);
  const focus = task === "focus";
  const correct = focus ? "left" : "right";
  return <div className="behavioral-instruction-note">
    <button className="secondary-button" type="button" aria-expanded={active} onClick={() => {setActive(!active); setAnswer(null);}}>Try an unscored example</button>
    {active && <div className="ev-practice" role="group" aria-label="Unscored example">
      <p>{focus ? "Which way does the middle arrow point?" : "Match by shape. Which target matches the triangle?"}</p>
      {focus ? <strong className="example-arrows" aria-label="Right, right, left, right, right">› › ‹ › ›</strong>
        : <div className="cardsort-example-row"><CardShape color="amber" shape="circle"/><CardShape color="blue" shape="triangle"/><span>← Targets · Test →</span><CardShape color="amber" shape="triangle" large/></div>}
      <div className="flow-actions">{["left","right"].map(side => <button className="secondary-button" type="button" key={side} onClick={() => setAnswer(side)}>{side === "left" ? "Left" : "Right"}</button>)}</div>
      <p role="status">{answer === null ? "" : answer === correct ? "Correct. This response is unscored." : "Try again using the rule above."}</p>
    </div>}
  </div>;
}

function makeSessionId() { return globalThis.crypto?.randomUUID?.() || `attendx-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`; }

export default function CognitiveTest({ onExit, onDone, onSaved, onActivityChange, onViewSession, onDownloadReport, participantId, assessmentSessionId }) {
  const [screen, setScreen] = useState("overview");
  const [events, setEvents] = useState([]);
  const [sessions, setSessions] = useState(() => listBehavioralSessions(participantId, assessmentSessionId));
  const [seed, setSeed] = useState(null);
  const [sessionId, setSessionId] = useState(null);
  const [plan, setPlan] = useState([]);
  const [trialIndex, setTrialIndex] = useState(0);
  const [visible, setVisible] = useState(false);
  const [responsePending, setResponsePending] = useState(false);
  const [elapsed, setElapsed] = useState(0);
  const [showExit, setShowExit] = useState(false);
  const [interrupted, setInterrupted] = useState(false);
  const [savedRecord, setSavedRecord] = useState(null);
  const sessionRef = useRef(null);
  const eventsRef = useRef([]);
  const currentPlanRef = useRef([]);
  const currentTrialRef = useRef(0);
  const screenRef = useRef(screen);
  const activeRef = useRef(false);
  const responseLockRef = useRef(false);
  const onsetRef = useRef(null);
  const startMonoRef = useRef(null);
  const taskStartRef = useRef({});
  const taskDurationsRef = useRef({});
  const pointerTypeRef = useRef(null);
  const terminalRef = useRef(false);
  const latestSession = sessions[0] || null;
  const trial = plan[trialIndex];
  const totalScored = events.filter((event) => event.is_scored).length;
  const overallProgress = Math.round(Math.min(1, totalScored / 50) * 100);
  screenRef.current = screen;
  eventsRef.current = events;
  currentPlanRef.current = plan;
  currentTrialRef.current = trialIndex;

  useEffect(() => {
    let active = true;
    hydrateBehavioralSessions(participantId, assessmentSessionId).then(() => {
      if (active) setSessions(listBehavioralSessions(participantId, assessmentSessionId));
    }).catch(() => { /* Existing local records remain available if the account service is offline. */ });
    return () => { active = false; };
  }, [participantId, assessmentSessionId]);

  useEffect(() => {
    onActivityChange?.(screen !== "overview");
    return () => onActivityChange?.(false);
  }, [screen, onActivityChange]);

  useEffect(() => {
    if (!startMonoRef.current || showExit || screen === "overview" || screen === "results") return undefined;
    const timer = window.setInterval(() => setElapsed(Math.floor((performance.now() - startMonoRef.current) / 1000)), 200);
    return () => window.clearInterval(timer);
  }, [screen, showExit]);

  useEffect(() => {
    if (showExit || (screen !== "flanker-task" && screen !== "card-sort-task")) return undefined;
    activeRef.current = false;
    responseLockRef.current = false;
    setVisible(false);
    onsetRef.current = null;
    const fixation = window.setTimeout(() => {
      if (screenRef.current !== screen) return;
      onsetRef.current = { monotonic: performance.now(), timestamp: new Date().toISOString() };
      activeRef.current = true;
      setVisible(true);
    }, 500);
    return () => window.clearTimeout(fixation);
  }, [screen, trialIndex, sessionId, showExit]);

  useEffect(() => {
    if (showExit || !visible || (screen !== "flanker-task" && screen !== "card-sort-task")) return undefined;
    const timer = window.setTimeout(() => respond(null, "timeout"), 5000);
    return () => window.clearTimeout(timer);
  }, [visible, screen, trialIndex, showExit]);

  useEffect(() => {
    if (!responsePending) return undefined;
    const timer = window.setTimeout(() => {
      setResponsePending(false);
      const currentPlan = currentPlanRef.current;
      const nextIndex = currentTrialRef.current + 1;
      if (nextIndex < currentPlan.length) setTrialIndex(nextIndex);
      else if (screenRef.current === "flanker-task") finishFlanker();
      else if (screenRef.current === "card-sort-task") finishCardSort();
    }, 180);
    return () => window.clearTimeout(timer);
  }, [responsePending]);

  useEffect(() => {
    const taskActive = screen === "flanker-task" || screen === "card-sort-task";
    if (!taskActive) return undefined;
    const onKeyDown = (event) => {
      if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
      const target = event.target;
      if (target?.isContentEditable || target?.matches?.("input,textarea,select") || target?.closest?.("button:not(.behavioral-response-button):not(.cardsort-choice)")) return;
      event.preventDefault();
      if (event.repeat) return;
      respond(event.key === "ArrowLeft" ? "left" : "right", "keyboard");
    };
    const onVisibility = () => {
      if (document.visibilityState !== "hidden" || !sessionRef.current) return;
      setInterrupted(true);
      const event = {
        session_id: sessionRef.current.session_id, assessment_session_id: assessmentSessionId, participant_id: participantId,
        task_name: screen === "flanker-task" ? "flanker" : "card_sort", task_version: BEHAVIORAL_TASK_VERSION,
        trial_index: currentTrialRef.current + 1, block_name: screen === "flanker-task" ? "flanker_scored" : "card_sort_scored",
        stimulus_onset_timestamp: onsetRef.current?.timestamp || null, response_timestamp: new Date().toISOString(),
        reaction_time_ms: null, response: null, expected_response: null, is_correct: null,
        is_omission: false, is_timeout: false, input_method: "browser_visibility", is_scored: false,
        is_practice: false, session_status: "in_progress", event_type: "browser_tab_hidden",
      };
      appendEvent(event);
    };
    document.addEventListener("keydown", onKeyDown, true);
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      document.removeEventListener("keydown", onKeyDown, true);
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [screen, participantId]);

  useEffect(() => {
    if (screen !== "flanker-task" && screen !== "card-sort-task") return undefined;
    return () => {
      if (terminalRef.current || !sessionRef.current || !["flanker-task", "card-sort-task"].includes(screenRef.current)) return;
      saveIncomplete("assessment_unmounted", true);
    };
  }, [screen, participantId]);

  const scoredEvents = useMemo(() => events.filter((event) => event.is_scored), [events]);

  function appendEvent(event) {
    const next = [...eventsRef.current, event];
    eventsRef.current = next;
    sessionRef.current.events = next;
    setEvents(next);
  }

  function startNewAssessment() {
    const nextSeed = Math.floor(Math.random() * 2 ** 31) || 1;
    const id = makeSessionId();
    const startDate = new Date();
    setSeed(nextSeed); setSessionId(id); setEvents([]); eventsRef.current = [];
    setElapsed(0); setInterrupted(false); setSavedRecord(null);
    taskDurationsRef.current = {}; taskStartRef.current = {};
    startMonoRef.current = performance.now(); terminalRef.current = false;
    sessionRef.current = { session_id: id, assessment_session_id: assessmentSessionId, participant_id: participantId, task_version: BEHAVIORAL_TASK_VERSION, started_at: startDate.toISOString(), events: [], features: {}, metadata: { task_version: BEHAVIORAL_TASK_VERSION, seed: nextSeed } };
    setScreen("flanker-instructions");
  }

  function beginFlanker() {
    setPlan(makeFlankerTrials(seed)); setTrialIndex(0); taskStartRef.current.flanker = performance.now(); setScreen("flanker-task");
  }

  async function persistSession(status, { partial = false, keepalive = false, reason = null } = {}) {
    if (!sessionRef.current) return null;
    const allEvents = eventsRef.current.map((event) => ({ ...event, session_status: status }));
    const flankerEvents = allEvents.filter((event) => event.task_name === "flanker");
    const cardEvents = allEvents.filter((event) => event.task_name === "card_sort");
    const flankerDone = taskDurationsRef.current.flanker != null;
    const cardDone = taskDurationsRef.current.card_sort != null;
    const features = {
      ...(flankerEvents.length ? deriveFlankerFeatures(flankerEvents) : {}),
      ...(cardEvents.length ? deriveCardSortFeatures(cardEvents) : {}),
      model_compatibility: "pending_validation",
    };
    const duration = performance.now() - startMonoRef.current;
    const record = {
      ...sessionRef.current,
      feature_schema_version: BEHAVIORAL_FEATURE_SCHEMA_VERSION,
      status,
      completed_at: status === "completed" ? new Date().toISOString() : null,
      events: allEvents,
      features,
      task_summaries: {
        flanker: flankerDone ? deriveFlankerFeatures(flankerEvents) : null,
        card_sort: cardDone ? deriveCardSortFeatures(cardEvents) : null,
      },
      metadata: {
        ...sessionRef.current.metadata,
        task_version: BEHAVIORAL_TASK_VERSION,
        flanker_duration_ms: taskDurationsRef.current.flanker ?? (screenRef.current === "flanker-task" ? performance.now() - taskStartRef.current.flanker : null),
        card_sort_duration_ms: taskDurationsRef.current.card_sort ?? (screenRef.current === "card-sort-task" ? performance.now() - taskStartRef.current.card_sort : null),
        total_duration_ms: duration,
        interrupted: interrupted || allEvents.some((event) => event.event_type === "browser_tab_hidden"),
        interruption_count: allEvents.filter((event) => event.event_type === "browser_tab_hidden").length,
        current_task: screenRef.current.includes("flanker") ? "flanker" : screenRef.current.includes("card-sort") ? "card_sort" : null,
        incomplete_reason: reason,
        partial,
      },
    };
    sessionRef.current = record; terminalRef.current = status === "completed";
    const stored = await saveBehavioralSession(participantId, record, { keepalive });
    setSessions(listBehavioralSessions(participantId, assessmentSessionId));
    window.dispatchEvent(new CustomEvent("attendx:behavioral-saved"));
    return stored;
  }

  function saveIncomplete(reason = "participant_exit", keepalive = false) {
    if (!sessionRef.current || terminalRef.current) return;
    terminalRef.current = true;
    const pending = persistSession("incomplete", { partial: true, keepalive, reason });
    terminalRef.current = true;
    return pending;
  }

  function finishFlanker() {
    activeRef.current = false; setVisible(false);
    taskDurationsRef.current.flanker = performance.now() - taskStartRef.current.flanker;
    setScreen("card-sort-instructions");
    persistSession("incomplete", { partial: true, reason: "flanker_complete_card_sort_pending" });
  }

  function beginCardSort() {
    terminalRef.current = false;
    const nextSeed = seed ^ 0xC0FFEE;
    setPlan(makeCardSortTrials(nextSeed)); setTrialIndex(0); taskStartRef.current.card_sort = performance.now(); setScreen("card-sort-task");
  }

  async function finishCardSort() {
    activeRef.current = false; setVisible(false);
    taskDurationsRef.current.card_sort = performance.now() - taskStartRef.current.card_sort;
    terminalRef.current = true;
    const stored = await persistSession("completed");
    setSavedRecord(stored);
    setSessions(listBehavioralSessions(participantId, assessmentSessionId));
    setScreen("results"); onSaved?.();
  }

  function respond(response, inputMethod) {
    const activeScreen = screenRef.current;
    const isFlanker = activeScreen === "flanker-task";
    if ((!isFlanker && activeScreen !== "card-sort-task") || !activeRef.current || responseLockRef.current) return;
    const currentTrial = currentPlanRef.current[currentTrialRef.current];
    const onset = onsetRef.current;
    if (!currentTrial || !onset) return;
    const now = performance.now();
    const timedOut = inputMethod === "timeout";
    const expected = isFlanker ? currentTrial.target_direction : currentTrial.correct_target;
    const reactionTime = response == null ? null : Math.max(0, Math.round(now - onset.monotonic));
    if (reactionTime != null && reactionTime < 0) return;
    responseLockRef.current = true; activeRef.current = false; setVisible(false);
    const taskName = isFlanker ? "flanker" : "card_sort";
    appendEvent({
      session_id: sessionRef.current.session_id, assessment_session_id: assessmentSessionId, participant_id: participantId,
      task_name: taskName, task_version: BEHAVIORAL_TASK_VERSION,
      trial_index: currentTrial.trial_index, block_name: isFlanker ? "flanker_scored" : "card_sort_scored",
      stimulus_id: currentTrial.stimulus_id,
      stimulus_onset_timestamp: onset.timestamp, stimulus_onset_monotonic_ms: onset.monotonic,
      trial_end_timestamp: new Date().toISOString(),
      response_timestamp: response == null ? null : new Date().toISOString(), response_monotonic_ms: response == null ? null : now,
      reaction_time_ms: reactionTime, response, expected_response: expected,
      is_correct: response != null && response === expected, is_omission: response == null, is_timeout: timedOut,
      input_method: inputMethod, is_scored: true, is_practice: false, session_status: "in_progress",
      anticipatory_response: reactionTime != null && reactionTime < 150,
      rt_summary_valid: reactionTime != null && reactionTime >= 150 && reactionTime <= 5000 && response === expected,
      rt_exclusion_reason: reactionTime != null && reactionTime < 150 ? "anticipatory_below_150ms" : response != null && response !== expected ? "incorrect_response" : null,
      ...(isFlanker ? {
        condition: currentTrial.condition, trial_type: currentTrial.condition,
        target_direction: currentTrial.target_direction, flanker_direction: currentTrial.flanker_direction,
        response_direction: response,
      } : {
        current_rule: currentTrial.current_rule, previous_rule: currentTrial.previous_rule,
        rule_transition: currentTrial.rule_transition, trial_type: currentTrial.trial_type,
        stimulus_color: currentTrial.stimulus_color, stimulus_shape: currentTrial.stimulus_shape,
        correct_target: currentTrial.correct_target, selected_target: response,
        color_side: currentTrial.color_side, shape_side: currentTrial.shape_side,
      }),
    });
    setResponsePending(true);
  }

  function choosePointerResponse(response) {
    const inputMethod = pointerTypeRef.current === "touch" || pointerTypeRef.current === "pen" ? "touch" : pointerTypeRef.current === "mouse" ? "mouse" : "keyboard";
    pointerTypeRef.current = null;
    respond(response, inputMethod);
  }

  async function confirmExit() {
    setShowExit(false); activeRef.current = false; setVisible(false);
    if (sessionRef.current && !terminalRef.current) await saveIncomplete("participant_exit");
    (onDone || onExit)?.();
  }

  function requestExit() {
    if (activeTask) { activeRef.current = false; setVisible(false); }
    setShowExit(true);
  }

  const statusText = latestSession?.status === "completed" ? "Completed" : latestSession?.status === "incomplete" ? "Incomplete" : "Not started";
  const incompleteExists = latestSession?.status === "incomplete";
  const completedRecord = sessions.find((item) => item.status === "completed" && item.assessment_session_id === assessmentSessionId);
  const activeTask = screen === "flanker-task" ? "flanker" : screen === "card-sort-task" ? "card_sort" : null;
  const taskName = activeTask === "flanker" ? "Focus" : "Rule Shift";
  const taskCount = activeTask ? TRIALS[activeTask] : 0;
  const answeredThisTask = activeTask ? events.filter((event) => event.task_name === activeTask && event.is_scored).length : 0;
  const taskProgress = activeTask ? Math.round((answeredThisTask / taskCount) * 100) : 0;

  return <div className={`behavioral-shell ${activeTask ? "behavioral-running" : ""}`}>
    {screen === "overview" && <section className="behavioral-overview">
      <button className="behavioral-back" type="button" onClick={onDone || onExit}><ArrowLeft size={16}/> Back to analysis</button>
      <span className="eyebrow">EXPLORATORY BROWSER TASKS</span><h1>Cognitive assessment lab</h1>
      <p className="behavioral-lead">Complete Focus and Rule Shift in this participant session.</p>
      <div className="behavioral-task-cards">
        <article><span className="behavioral-task-number">01</span><h2>Focus</h2><p>Identify the central direction while ignoring surrounding distractions.</p><div><strong>Construct</strong><span>Attention and inhibitory control</span></div><small>20 scored trials · Approximately 3–4 minutes</small></article>
        <article><span className="behavioral-task-number">02</span><h2>Rule Shift</h2><p>Follow changing rules while matching objects by their features.</p><div><strong>Construct</strong><span>Cognitive flexibility and attention</span></div><small>16 scored trials · Approximately 2–3 minutes</small></article>
      </div>
      <div className="behavioral-overview-bottom"><div className="behavioral-progress-label"><span>Assessment progress</span><strong>{statusText}</strong></div><div className="behavioral-progress-track"><i style={{ width: latestSession?.status === "completed" ? "100%" : "0%" }}/></div><button className="primary-button" onClick={completedRecord ? () => {setSavedRecord(completedRecord);setScreen("results");} : startNewAssessment}>{completedRecord ? "View task results" : "Start assessment"}</button></div>
      {incompleteExists && <p className="behavioral-age-note" role="status">An incomplete session is saved with its recorded responses. Starting a new assessment keeps that session unchanged.</p>}
      
      <p className="behavioral-research-note">Focus and Rule Shift provide exploratory task metrics. The frozen research classifiers require HBN-compatible SAAT measures and verified NIH scores.</p>
    </section>}

    {screen === "flanker-instructions" && <section className="behavioral-instruction-page"><header className="behavioral-topbar"><button className="behavioral-back" onClick={onDone || onExit}><ArrowLeft size={16}/> Participant session</button><span>ATTENDX · FOCUS</span></header><div className="behavioral-instruction-card"><span className="eyebrow">TASK 01 · ATTENTION</span><h1>Focus on the middle arrow.</h1><p>You will see five arrows in a row. Look at the arrow in the middle. Choose whether it points LEFT or RIGHT. Ignore the arrows around it.</p><div className="behavioral-example-grid"><article><div className="example-arrows" aria-label="All arrows point left">{[0,1,2,3,4].map((item)=><span key={item}>‹</span>)}</div><strong>Same direction</strong><p>All arrows point the same way. Select LEFT.</p></article><article><div className="example-arrows" aria-label="Middle arrow points left, surrounding arrows point right">{[0,1,2,3,4].map((item)=><span key={item} className={item === 2 ? "left" : "right"}>{item === 2 ? "‹" : "›"}</span>)}</div><strong>Different middle arrow</strong><p>The middle arrow points the other way. Select LEFT.</p></article></div><p className="behavioral-instruction-note">Use the LEFT and RIGHT arrow keys, or select the on-screen buttons. The task has 20 scored trials, takes about 3–4 minutes, and shows no correctness feedback. A timer records elapsed time.</p><PracticeExample task="focus"/><div className="behavioral-dialog-actions"><button className="secondary-button" onClick={onDone || onExit}>Cancel</button><button className="primary-button" onClick={beginFlanker}>Begin Focus</button></div></div></section>}

    {activeTask && <section className="behavioral-live" aria-label={taskName} tabIndex={-1}>
      <header className="behavioral-live-header"><div><span className="eyebrow">{taskName.toUpperCase()}</span><strong>Scored assessment</strong></div><div className="behavioral-live-meta"><span><Clock3 size={15}/> {formatElapsed(elapsed)} elapsed</span><span>Trial {trialIndex + 1} / {taskCount}</span><span>Overall {overallProgress}%</span><button className="behavioral-exit" onClick={requestExit}>Exit assessment</button></div></header>
      <div className="behavioral-progress-track" role="progressbar" aria-label="Task progress" aria-valuemin="0" aria-valuemax="100" aria-valuenow={taskProgress}><i style={{ width: `${taskProgress}%` }}/></div>
      <div className="behavioral-trial-area">{!visible ? <span className="behavioral-fixation" aria-label="Fixation">+</span> : <>
        {activeTask === "flanker" ? <FlankerStimulus trial={trial}/> : <CardStimulus trial={trial} onSelect={choosePointerResponse} onPointerDown={(event) => { pointerTypeRef.current = event.pointerType; }}/>}
        {activeTask === "flanker" && <div className="behavioral-response-buttons"><button className="behavioral-response-button" type="button" onPointerDown={(event) => { pointerTypeRef.current = event.pointerType; }} onClick={() => choosePointerResponse("left")}><kbd>←</kbd> LEFT</button><button className="behavioral-response-button" type="button" onPointerDown={(event) => { pointerTypeRef.current = event.pointerType; }} onClick={() => choosePointerResponse("right")}><kbd>→</kbd> RIGHT</button></div>}
      </>}</div>
      <footer className="behavioral-live-footer"><span><kbd>←</kbd> or <kbd>→</kbd> to respond</span><span>{activeTask === "flanker" ? "Select the direction of the middle arrow" : "Read the rule, then choose a target card"}</span></footer>
    </section>}

    {screen === "card-sort-instructions" && <section className="behavioral-instruction-page"><header className="behavioral-topbar"><button className="behavioral-back" onClick={onDone || onExit}><ArrowLeft size={16}/> Participant session</button><span>ATTENDX · RULE SHIFT</span><button className="behavioral-exit" onClick={requestExit}>Exit assessment</button></header><div className="behavioral-instruction-card card-sort-dialog"><span className="eyebrow">TASK 02 · FLEXIBILITY</span><h1>Follow the sorting rule.</h1><p>Focus is complete. Now continue to Rule Shift. You will see two target cards and one test card. Read the rule shown above the cards. Match by COLOR or SHAPE, then choose the target that follows the current rule. The rule can change, so read it before each response.</p><div className="card-sort-examples">
        <article><div className="cardsort-rule rule-color">MATCH BY <strong>COLOR</strong></div><div className="cardsort-example-row"><CardShape color="amber" shape="circle"/><span>+</span><CardShape color="blue" shape="triangle"/><span>→</span><CardShape color="amber" shape="triangle" large/></div><p>Color match: the test card is amber, so choose the LEFT target.</p></article>
        <article><div className="cardsort-rule rule-shape">MATCH BY <strong>SHAPE</strong></div><div className="cardsort-example-row"><CardShape color="amber" shape="circle"/><span>+</span><CardShape color="blue" shape="triangle"/><span>→</span><CardShape color="amber" shape="triangle" large/></div><p>Shape match: the test card is a triangle, so choose the RIGHT target.</p></article>
      </div><p className="behavioral-instruction-note">Use the LEFT and RIGHT arrow keys, or select a target card. This task has 16 scored trials, takes about 2–3 minutes, and shows no correctness feedback.</p><PracticeExample task="rule-shift"/><div className="behavioral-dialog-actions"><button className="secondary-button" onClick={onDone || onExit}>Back to analysis</button><button className="primary-button" onClick={beginCardSort}>Begin Rule Shift</button></div></div></section>}

    {screen === "results" && savedRecord && <BehavioralResultsDialog record={savedRecord} onRetrySave={async () => { const next = await saveBehavioralSession(participantId, savedRecord); setSavedRecord(next); setSessions(listBehavioralSessions(participantId, assessmentSessionId)); onSaved?.(); }} onDone={onDone || onExit} onViewSession={onViewSession} onDownloadReport={onDownloadReport}/>}

    {showExit && <div className="behavioral-modal-backdrop" role="presentation"><section className="behavioral-exit-modal" role="dialog" aria-modal="true" aria-labelledby="exit-title"><span className="eyebrow">LEAVE ASSESSMENT</span><h2 id="exit-title">Exit assessment?</h2><p>Are you sure you want to exit? Your current assessment will be marked incomplete.</p><div><button className="secondary-button" onClick={() => setShowExit(false)}>Continue assessment</button><button className="primary-button" onClick={confirmExit}>Exit assessment</button></div></section></div>}
  </div>;
}

import test from "node:test";
import assert from "node:assert/strict";
import {focusPlans, TASKS, focusEvent, summarizeFocus, SHORT_FOCUS_VERSION} from "./focusProtocol.js";

test("Focus preserves the audited SAAT target counts and existing browser task lengths",()=>{
  const [saat,flanker,card]=focusPlans(42);
  assert.deepEqual([saat.length,flanker.length,card.length],[80,20,16]);
  assert.equal(saat.slice(0,40).filter(trial=>trial.target).length,28);
  assert.equal(saat.slice(40).filter(trial=>trial.target).length,12);
});

test("SAAT classifies withholding, preserves real RT and excludes interrupted trials",()=>{
  const [task]=TASKS;
  const target={target:true,condition:"sustained_attention",stimulus_position:"upper",stimulus_id:"1"};
  const other={...target,target:false,stimulus_position:"lower",stimulus_id:"2"};
  const hit=focusEvent(task,target,100,{value:"respond",method:"keyboard",at:350});
  const reject=focusEvent(task,other,1200,null);
  const interrupted=focusEvent(task,{...other,stimulus_id:"3"},2400,null,true);
  assert.equal(hit.outcome,"hit");
  assert.equal(reject.outcome,"correct_rejection");
  assert.equal(interrupted.is_scored,false);
  const {task_summaries,metadata}=summarizeFocus([hit,reject,interrupted]);
  assert.equal(task_summaries.saat.totals.medianReactionTimeMs,250);
  assert.equal(task_summaries.saat.totals.validTrials,2);
  assert.equal(metadata.model_compatible,false);
});

test("short Focus balances the shortened conditions and uses their actual denominators",()=>{
  for(let seed=1;seed<=100;seed++) {
    const plans=focusPlans(seed,SHORT_FOCUS_VERSION);
    const [saat,flanker,card]=plans;
    assert.deepEqual(plans.map(plan=>plan.length),[40,12,12]);
    assert.equal(saat.slice(0,20).filter(t=>t.target && t.condition==="sustained_attention").length,14);
    assert.equal(saat.slice(20).filter(t=>t.target && t.condition==="inhibitory_control").length,6);
    for(const condition of ["congruent","incongruent"]) {
      for(const direction of ["left","right"]) {
        assert.equal(flanker.filter(t=>t.condition===condition && t.target_direction===direction).length,3);
      }
    }
    assert.equal(card.filter(t=>t.current_rule==="color").length,6);
    assert.equal(card.filter(t=>t.correct_target==="left").length,6);
    assert.ok([5,6].includes(card.filter(t=>t.trial_type==="switch").length));
  }

  const events=focusPlans(42,SHORT_FOCUS_VERSION).flatMap((plan,i)=>plan.map((trial,j)=>
    focusEvent(TASKS[i],trial,j*5000,null,false,SHORT_FOCUS_VERSION)));
  const {task_summaries,metadata}=summarizeFocus(events,SHORT_FOCUS_VERSION);
  assert.equal(task_summaries.saat.totals.validTrials,40);
  assert.equal(metadata.valid_trials,64);
  assert.equal(metadata.model_compatible,false);
});


test("experimental protocol restores complete blocks and resets its staircase", async () => {
 const {RESEARCH_FOCUS_VERSION,focusPlans,completedFocusTasks,researchSaatWindow}=await import("./focusProtocol.js");
 const tasks=focusPlans(123,RESEARCH_FOCUS_VERSION);
 assert.deepEqual(tasks.map(t=>t.length),[80,20,30]);
 assert.equal(tasks[0].slice(40).filter(t=>t.target).length,12);
 assert.equal(completedFocusTasks(64,RESEARCH_FOCUS_VERSION),0);
 assert.equal(completedFocusTasks(64),3);
 assert.equal(researchSaatWindow([{condition:"inhibitory_control",response_window_ms:700,outcome:"hit"}],tasks[0][40]),600);
 assert.equal(researchSaatWindow([{condition:"inhibitory_control",response_window_ms:600,outcome:"hit"}],tasks[0][41]),590);
});

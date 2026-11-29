import test from "node:test";
import assert from "node:assert/strict";
import { analysisVisual, collectionStage } from "./multimodalState.js";
import { convergencePoint, FUSION_STATES, interpolateFusion } from "../components/convergenceGeometry.js";

test("collection resumes from verified server state", () => {
  const details = { details:{age:20}, assets:[] };
  assert.equal(collectionStage(null), "details");
  assert.equal(collectionStage(details), "eeg");
  details.assets.push({modality:"eeg"});
  assert.equal(collectionStage(details), "mri");
  details.assets.push({modality:"mri"});
  assert.equal(collectionStage(details), "cognition");
  assert.equal(collectionStage({...details,cognition_recorded:true}), "ready");
});

test("only genuine model jobs drive the processing sculpture", () => {
  assert.equal(analysisVisual({kind:"descriptive",status:"completed",report_id:"1"},false), null);
  const job = {kind:"multimodal",status:"running"};
  assert.equal(analysisVisual(job,false), "running");
  assert.equal(analysisVisual({...job,phase:"feature_extraction"},false), "preparing");
  assert.equal(analysisVisual({...job,phase:"fusion"},false), "fusion");
  assert.equal(analysisVisual({...job,phase:"report_generation"},false), "report");
  assert.equal(analysisVisual({...job,status:"completed"},false), null);
  assert.equal(analysisVisual({...job,status:"completed",report_id:"1"},false), "complete");
});

test("the weave deforms and only the complete target reveals a report", () => {
  const idle = convergencePoint(2,.42,-.35,FUSION_STATES.ready,0);
  assert.deepEqual(idle,convergencePoint(2,.42,-.35,FUSION_STATES.ready,1));
  assert.notDeepEqual(idle,convergencePoint(2,.42,-.35,FUSION_STATES.fusion,1));
  assert.equal(FUSION_STATES.report[4],0);
  let current = FUSION_STATES.report;
  for (let i=0;i<200;i++) current=interpolateFusion(current,FUSION_STATES.complete,16);
  assert.deepEqual(current,FUSION_STATES.complete);
});

test("viewing ready saved measurements waits for deliberate submission", async () => {
  const { autoAnalysisDecision } = await import("./multimodalState.js");
  const ready = {session_id:"fixture", details:{age:21}, assets:[{modality:"eeg"},{modality:"mri"}], can_begin:true};
  const state = {requested:false, data:ready, id:ready.session_id};
  assert.equal(autoAnalysisDecision(state), "wait");
  assert.equal(autoAnalysisDecision({...state, requested:true}), "submit");
  assert.equal(autoAnalysisDecision({...state, requested:true, job:{status:"queued"}}), "stop");
});

test("both cognitive gateway operations preserve the intended policy", async () => {
  const { classify } = await import("../../api/assessment.js");
  assert.equal(classify("POST", "/api/multimodal/fixture/original-source"), null);
  assert.equal(classify("POST", "/api/multimodal/fixture/cognitive-pdf-import").kind, "json");
  assert.equal(classify("POST", "/api/assessment-sessions/fixture/cognitive-email/retry").limit, 0);
  assert.equal(classify("GET", "/api/assessment-sessions/fixture/cognitive-email/retry"), null);
});

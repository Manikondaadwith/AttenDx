import assert from "node:assert/strict";
import test from "node:test";
import { cognitiveAccepted, cognitivePhases, intakeError, uniqueHistorySources } from "./cognitiveIntake.js";

test("the analysis may auto-start only for an exact compatible owned collection source", () => {
  const confirmed = {session_id:"analysis",selected_cognitive_source_id:"source",cognition_compatible:true};
  assert.equal(cognitiveAccepted(confirmed,"analysis"),"source");
  assert.equal(cognitiveAccepted(confirmed,"analysis","source"),"source");
  assert.equal(cognitiveAccepted(confirmed,"other-analysis"),null);
  assert.equal(cognitiveAccepted(confirmed,"analysis","different"),null);
  assert.equal(cognitiveAccepted({...confirmed,cognition_compatible:false},"analysis"),null);
  assert.equal(cognitiveAccepted({...confirmed,selected_cognitive_source_id:null},"analysis"),null);
});

test("the History UI deduplicates immutable source IDs only, not similar assessment labels", () => {
  const entries=[{source_id:"one",assessment_id:"name",origin_report_ids:["r1"]},{source_id:"two",assessment_id:"name"},{source_id:"one",assessment_id:"name",origin_report_ids:["r1","r2"]}];
  assert.deepEqual(uniqueHistorySources(entries).map(record=>record.source_id), ["one","two"]);
  assert.deepEqual(uniqueHistorySources(entries)[0].origin_report_ids, ["r1","r2"]);
});

test("indeterminate server verification reports both checks and retains meaningful failures", () => {
  assert.match(cognitivePhases.verifying,/authenticity and checking compatibility/);
  assert.match(intakeError({status:401}),/sign-in expired/);
  assert.match(intakeError({name:"TimeoutError"}),/too long/);
  assert.equal(intakeError(new Error("The EEG recording hash does not match.")),"The EEG recording hash does not match.");
});

import test from "node:test";
import assert from "node:assert/strict";
import {explainReport} from "./explainReport.js";
const report={report_type:"amfn_model3",inference_status:"completed",decision:"ADHD",score:.975,threshold:.823360,experimental_demo:true,
 contributions:{values:{eeg:.1,mri:-.3,cognition:1.2}},
 eeg_sensitivity:{method:"frozen_feature_omission",condition:"EC",patterns:[{label:"Frontal delta activity",delta:.006},{label:"Parietal delta activity",delta:-.004}]},
 visualizations:{eeg:{},mri:{gray:{influence:true}},mri_composition:{tiv_cm3:1427.5,volumes_cm3:{gm:600,wm:500,csf:327.5}}},
 scientific_qc:{eeg:{eyes_closed_clean_seconds:70}},cognition:{attention:{sustained:{hit_rate:0,false_alarm_rate:0,median_reaction_time:null}},focus:{metrics:[["Accuracy","40.0%"]]},flexibility:{metrics:[["Accuracy","53.3%"]]}}};
test("automatic explanation uses saved scores, signed effects, measured band power and cognitive outcomes",()=>{
 const eeg={summary:{EC:{delta:{relative:.799},theta:{relative:.075},alpha:{relative:.032},beta:{relative:.078}},EO:{alpha:{relative:.1}}}};
 const mri={features:[{voxel:[1,2,3],world:[-2,4,6],effect:-.002}]};
 const text=explainReport(report,eeg,mri);
 for(const term of ["0.975","0.823360","0.152 above","Cognition +1.200","Frontal delta activity","Parietal delta activity","Delta 79.9%","Eyes open","Alpha 10.0%","1427.5 cm³","Gray matter 600.0 cm³","(-2, 4, 6)","No targets were correctly answered","40.0% accuracy","53.3% accuracy","not a personal probability"])assert.ok(text.replaceAll("−","-").includes(term),term);
 assert.ok(!text.includes("NaN"));assert.ok(!text.includes("undefined"));
});
test("missing visual measurements are not invented and a descriptive report is not classified",()=>{
 const text=explainReport(report);assert.match(text,/could not be retrieved/);assert.doesNotMatch(text,/79.9%/);
 assert.doesNotMatch(explainReport({report_type:"descriptive",score:1}),/ADHD-associated pattern/);
});
test("negative classification and legitimate zero are distinguished from missing",()=>{
 const text=explainReport({...report,decision:"NoDX",score:0,cognition:{attention:{sustained:{hit_rate:.5,false_alarm_rate:0,median_reaction_time:420}},time_unit:"ms"}});
 assert.match(text,/0.000/);assert.match(text,/below the cutoff/);assert.match(text,/420 ms/);assert.doesNotMatch(text,/No targets were correctly answered/);
});

import test from "node:test";
import assert from "node:assert/strict";
import { TOUR_STEPS, moveTour, pendingTour, rememberTour, spotlightRect } from "./workspaceTour.js";

test("tour covers actual landing pages without any task or report identifiers",()=>{
  assert.equal(TOUR_STEPS.length,7);
  assert.deepEqual(TOUR_STEPS.map(s=>s.page),["Overview","Multimodal analysis","Cognitive assessment","Analysis History","Research Brief","Overview","Help & guidance"]);
  assert.ok(TOUR_STEPS.every(s=>s.selector&&s.text&&s.title));
  assert.match(TOUR_STEPS[3].text,/emailed automatically/);
  assert.match(TOUR_STEPS[5].text,/Amoeba/);
});
test("next and back stop at tour boundaries",()=>{
  assert.equal(moveTour(0,-1),0);assert.equal(moveTour(0,1),1);assert.equal(moveTour(6,1),6);assert.equal(moveTour(6,-1),5);
});
test("pending tours are account-scoped and skipped or finished tours do not reopen",()=>{
  const map=new Map();const storage={getItem:k=>map.get(k),setItem:(k,v)=>map.set(k,v)};
  assert.equal(pendingTour("a",storage),false);
  rememberTour("a",true,storage);assert.equal(pendingTour("a",storage),true);assert.equal(pendingTour("b",storage),false);
  rememberTour("a",false,storage);assert.equal(pendingTour("a",storage),false);
});
test("tour works with denied browser storage",()=>{
  const storage={getItem(){throw Error("denied")},setItem(){throw Error("denied")}};
  assert.equal(pendingTour("a",storage),false);assert.doesNotThrow(()=>rememberTour("a",true,storage));
});
test("spotlight clips partial targets to viewport and rejects offscreen or empty targets",()=>{
  assert.deepEqual(spotlightRect({left:10,top:20,right:110,bottom:120,width:100,height:100},100,100),{left:2,top:12,width:98,height:88});
  assert.equal(spotlightRect(null,100,100),null);
  assert.equal(spotlightRect({left:150,top:10,right:170,bottom:30,width:20,height:20},100,100),null);
  assert.equal(spotlightRect({left:10,top:10,right:10,bottom:10,width:0,height:0},100,100),null);
});

import { useEffect, useState } from "react";
import { PLANES, PLANE_AXES, TISSUES } from "./mriPresentation.js";
import Model3Results from "./Model3Results.jsx";

const channels=Array.from({length:69},(_,i)=>{
  const angle=i*Math.PI*(3-Math.sqrt(5)), r=.438*Math.sqrt(i/69);
  return {id:`Demo ${i+1}`,x:.5+Math.sin(angle)*r,y:.5-Math.cos(angle)*r,status:i%17===12?"excluded":"accepted"};
});
const bands={delta:[1,4],theta:[4,8],alpha:[8,13],beta:[13,30]};
const f=Array.from({length:179},(_,i)=>(i+2)*.25);
const peak=(v,center,width)=>Math.exp(-(((v-center)/width)**2));
const region=(s,x,y,width)=>Math.exp(-((s.x-x)**2+(s.y-y)**2)/width**2);
function recording(sensor,condition){
  const closed=condition==="EC";
  return f.map(x=>.02 + (.19+1.1*region(sensor,.58,.5,.24))*peak(x,2.4,.95)
    + (.18+1.45*region(sensor,.44,.24,.17))*peak(x,6,1)
    + (.11+(closed?2.85:1.4)*region(sensor,.51,.71,.16))*peak(x,10.5,1.15)
    + (.05+.35*region(sensor,closed?.43:.62,.47,.21))*peak(x,20,3.25));
}
function precision(spectrum,lo,hi,inclusive){
  const pixels=f.map((x,i)=>[x,spectrum[i]]).filter(([x])=>x>=lo&&(inclusive?x<=hi:x<hi));
  return pixels.slice(1).reduce((sum,[x,value],i)=>sum+(value+pixels[i][1])*(x-pixels[i][0])/2,0);
}
const conditions=Object.fromEntries(["EC","EO"].map(condition=>[condition,Object.fromEntries(channels.filter(s=>s.status==="accepted").map(sensor=>{
  const psd=recording(sensor,condition);
  const denominator=precision(psd,1,30,true);
  const absolute=Object.fromEntries(Object.entries(bands).map(([band,[lo,hi]])=>[band,precision(psd,lo,hi,band==="beta")]));
  const relative=Object.fromEntries(Object.entries(absolute).map(([band,value])=>[band,value/denominator]));
  return [sensor.id,{absolute,relative,psd}];
}))]));
const summary=Object.fromEntries(Object.entries(conditions).map(([condition,records])=>[condition,
  Object.fromEntries(Object.keys(bands).map(band=>{
    const items=Object.values(records);
    return [band,{relative:items.reduce((total,x)=>total+x.relative[band],0)/items.length,electrodes:items.length}];
  }))]));
const decode = value => Uint8Array.from(atob(value), char => char.charCodeAt(0));
const rgb = hex => [1, 3, 5].map(i => Number.parseInt(hex.slice(i, i + 2), 16));
const tissueColors = TISSUES.map(item => rgb(item.color));

function images(fixture, { plane, index, mode, tissue }) {
  if (!fixture) throw new Error("The local MRI preview is unavailable");
  const { shape, spacing, affine } = fixture.spec;
  const axis = PLANES.findIndex(name => name.toLowerCase() === plane);
  const [h, v] = PLANE_AXES[axis];
  const [width, height] = [shape[h], shape[v]];
  const canvas = document.createElement("canvas");
  canvas.width = width;
  canvas.height = height;
  const ctx = canvas.getContext("2d");
  const image = ctx.createImageData(width, height);
  const xyz = [0, 0, 0];
  xyz[axis] = index;
  for (let y = 0; y < height; y++) for (let x = 0; x < width; x++) {
    xyz[h] = x;
    xyz[v] = height - 1 - y;
    const source = (xyz[0] * shape[1] + xyz[1]) * shape[2] + xyz[2];
    const offset = 4 * (y * width + x);
    if (mode === "tissue") {
      const label = fixture.tissue[source];
      if (label && (!tissue || tissue === label)) image.data.set([...tissueColors[label - 1], 255], offset);
    } else {
      const value = fixture.anatomy[source];
      image.data.set([value, value, value, 255], offset);
    }
  }
  ctx.putImageData(image, 0, 0);
  const png = () => canvas.toDataURL("image/png").split(",")[1];
  const base = png();
  ctx.clearRect(0, 0, width, height);
  const effects = mode === "gray" ? fixture.effects.filter(point => point[axis] === index).map(point => {
    const voxel = point.slice(0, 3), effect = point[3];
    ctx.fillStyle = effect > 0 ? "#e79a61" : "#76d2b4";
    ctx.globalAlpha = (Math.abs(effect) / fixture.maxEffect) ** .45;
    ctx.fillRect(voxel[h], height - 1 - voxel[v], 1, 1);
    const world = affine.slice(0, 3).map(row => row[3] + voxel.reduce((sum, n, i) => sum + n * row[i], 0));
    return { voxel, world, effect };
  }) : [];
  const codes = fixture.spec.axis_codes;
  const opposite = { L: "R", R: "L", A: "P", P: "A", S: "I", I: "S" };
  return { image: base, overlay: effects.length ? png() : null, effects,
    directions: [opposite[codes[h]], codes[h], codes[v], opposite[codes[v]]],
    aspect: width * spacing[h] / (height * spacing[v]), index };
}

async function illustrativeLoader(fixture,_id,params){
  if(params.kind==="eeg")return {sensors:channels,conditions,summary,bands,totalPowerHz:[1,30]};
  if(params.kind==="mri")return images(fixture,params);
  if(params.kind==="mri-summary")return fixture.summary;
  const measurement=conditions[params.condition]?.[params.electrode];
  if(!measurement)throw Error("no illustrative electrode");
  return {...measurement,frequencies:f};
}

const sample={
  report_id:"development-preview",assessment_id:"Illustrative fixture",created_at:"2026-11-28T00:00:00Z",
  report:{decision:"ADHD",score:.8637,threshold:.8233600276082677,contributions:{
    unit:"calibrated log-odds",reference:"Illustrative reference",values:{eeg:.7,mri:-.3,cognition:.5}},
    eeg_sensitivity:{method:"frozen_feature_omission",condition:"EC",reference:"Illustrative omission reference for the development preview.",patterns:[
      {label:"Frontal theta activity",delta:.066},{label:"Posterior alpha power",delta:.049},
      {label:"Central beta activity",delta:-.033},{label:"Alpha peak frequency",delta:.019}]},
    visualizations:{eeg:true},
    cognition:{provenance:"Illustrative task measurements",time_unit:"ms",attention:{impulsive:{hit_rate:.83,false_alarm_rate:.12,median_reaction_time:510},
      sustained:{hit_rate:.91,false_alarm_rate:.09}},focus:{metrics:[["Accuracy","85%"],["Correct responses","17 / 20"],["Median valid response time","657 ms"]]},
      flexibility:{metrics:[["Accuracy","87%"],["Switch trials","79%"],["Median valid response time","795 ms"]]}}}
};

export default function Model3Preview() {
  const [fixture, setFixture] = useState(null);
  useEffect(() => {
    const controller = new AbortController();
    fetch("/__attendx/mri-preview", { signal: controller.signal }).then(response => {
      if (!response.ok) return null;
      return response.json();
    }).then(payload => {
      if (!payload || controller.signal.aborted) return;
      const { spec, effects } = payload;
      setFixture({ ...payload, anatomy: decode(payload.anatomy), tissue: decode(payload.tissue),
        maxEffect: Math.max(...effects.map(point => Math.abs(point[3]))),
        volumes: { original: { ...spec, space: "Reference anatomy" },
          gray: { ...spec, space: "Template grid", influence: true },
          tissue: { ...spec, space: "Reference tissue segmentation" } } });
    }).catch(() => {});
    return () => controller.abort();
  }, []);
  const report = fixture ? { ...sample.report, visualizations: { ...sample.report.visualizations, mri: fixture.volumes,
    mri_composition: fixture.composition } } : sample.report;
  return <Model3Results item={{ ...sample, report }} loader={(...args) => illustrativeLoader(fixture, ...args)} preview download={() => window.print()}/>;
}

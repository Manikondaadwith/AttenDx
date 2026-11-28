import { useEffect, useId, useRef, useState } from "react";
import { Activity, Brain, Radio } from "lucide-react";

function VisualTitle({ icon: Icon, children }) {
  return <header className="rv-title"><span className="rv-icon"><Icon size={18}/></span><h3>{children}</h3></header>;
}

function ProbabilityTimeline({ samples }) {
  const gradient = useId();
  if (!samples?.length) return null;
  const minTime = samples[0].seconds;
  const maxTime = samples[samples.length - 1].seconds;
  const left = 44, right = 570, top = 20, bottom = 166;
  const x = (v) => left + (v - minTime) / (maxTime - minTime || 1) * (right - left);
  const y = (v) => bottom - v * (bottom - top);
  const path = samples.map((p, i) => `${i ? "L" : "M"}${x(p.seconds).toFixed(2)},${y(p.probability).toFixed(2)}`).join(" ");
  return <article className="rv-card rv-timeline">
    <VisualTitle icon={Activity}>Probability timeline</VisualTitle>
    <p>Illustrative model output across an example EEG recording.</p>
    <svg viewBox="0 0 590 205" role="img" aria-label="Illustrative probability over example recording time in seconds">
      <defs><linearGradient id={gradient} x1="0" y1="0" x2="0" y2="1" gradientUnits="objectBoundingBox"><stop offset="0%" stopColor="#309693" stopOpacity=".42"/><stop offset="100%" stopColor="#309693" stopOpacity=".04"/></linearGradient></defs>
      {[0, .25, .5, .75, 1].map((v) => <g key={v}><path d={`M${left} ${y(v)} H${right}`} className="rv-gridline"/><text x={left - 7} y={y(v) + 4} textAnchor="end">{v * 100}%</text></g>)}
      <path d={`${path} L${right},${bottom} H${left} Z`} fill={`url(#${gradient})`}/>
      <path d={path} fill="none" stroke="#197777" strokeWidth="2.5" strokeLinejoin="round"/>
      {[0, .25, .5, .75, 1].map((fraction) => {
        const t = minTime + fraction * (maxTime - minTime);
        return <text key={fraction} x={x(t)} y={189} textAnchor="middle">{Math.round(t)} s</text>;
      })}
    </svg>
  </article>;
}

function ScalpMap({ electrodes }) {
  const clipId = useId();
  const glowId = useId();
  if (!electrodes?.length) return null;
  const coordinate = (v) => 20 + 180 * v;
  return <article className="rv-card rv-scalp">
    <VisualTitle icon={Radio}>Electrode map</VisualTitle>
    <p>Example activity across scalp positions.</p>
    <svg viewBox="0 0 220 218" role="img" aria-label="Illustrative electrode heat map, head viewed from above with forehead at the top">
      <defs><clipPath id={clipId}><ellipse cx="110" cy="110" rx="92" ry="94"/></clipPath><radialGradient id={glowId}><stop stopColor="#ffad69" offset="0"/><stop stopColor="#f5b679" stopOpacity=".72" offset=".35"/><stop stopColor="#f6c682" stopOpacity="0" offset="1"/></radialGradient></defs>
      <path d="M99 19 L110 5 L121 19 M18 93 Q5 92 13 120 Q14 128 21 129 M202 93 Q215 92 207 120 Q206 128 199 129" fill="none" stroke="#517879" strokeWidth="2"/>
      <ellipse cx="110" cy="110" rx="92" ry="94" fill="#3a757b" stroke="#517879" strokeWidth="2"/>
      <g clipPath={`url(#${clipId})`}>{electrodes.map(p => <circle key={p.label} cx={coordinate(p.x)} cy={coordinate(p.y)} r="52" fill={`url(#${glowId})`} opacity={Math.max(0, Math.min(1, p.intensity))}/>)}</g>
      <g fill="none" stroke="#fff" strokeOpacity=".3" strokeDasharray="3 4"><path d="M110 18 V203 M19 110 H201"/></g>
      {electrodes.map(p => <g key={p.label} transform={`translate(${coordinate(p.x)} ${coordinate(p.y)})`}><circle r="3" fill="#fdfcf9" stroke="#254953"/><text textAnchor="middle" y="13" className="rv-electrode">{p.label}</text></g>)}
    </svg>
    <div className="rv-scale"><span>Lower</span><i/><span>Higher</span></div>
  </article>;
}

export function SliceCanvas({ label, slice, showHeat = false }) {
  const canvasRef = useRef(null);
  useEffect(() => {
    const context = canvasRef.current?.getContext("2d");
    if (!context) return;
    const image = context.createImageData(slice.width, slice.height);
    for (let i = 0; i < slice.pixels.length; i++) {
      const gray = slice.pixels[i];
      const heat = showHeat ? Math.max(0, Math.min(1, slice.heat?.[i] || 0)) : 0;
      const alpha = Math.max(0, (heat - .22) / .78) * .85;
      const color = [246, 123 + 73 * heat, 56];
      for (let c = 0; c < 3; c++) image.data[4 * i + c] = gray * (1 - alpha) + color[c] * alpha;
      image.data[4 * i + 3] = 255;
    }
    context.putImageData(image, 0, 0);
  }, [slice, showHeat]);
  return <canvas ref={canvasRef} width={slice.width} height={slice.height} role="img" aria-label={label}/>;
}

export default function ReportIllustrations({ illustrations }) {
  const [showHeat, setShowHeat] = useState(true);
  const slices = Object.entries(illustrations.slices || {});
  return <section className="rv-section" aria-label="Illustrative model output">
    <div className="rv-section-heading"><h2>Model visualizations</h2><span>Illustrative data</span></div>
    <div className="rv-neural-grid"><ProbabilityTimeline samples={illustrations.timeline}/><ScalpMap electrodes={illustrations.electrodes}/></div>
    {slices.length > 0 && <article className="rv-card rv-mri">
      <div className="rv-mri-header"><div><VisualTitle icon={Brain}>MRI slice explorer</VisualTitle><p>Three anatomical planes of an illustrative volume.</p></div>
        <div className="rv-switch" role="group" aria-label="MRI display mode">
          <button type="button" aria-pressed={!showHeat} onClick={() => setShowHeat(false)}>Grayscale</button>
          <button type="button" aria-pressed={showHeat} onClick={() => setShowHeat(true)}>Heat map</button>
        </div>
      </div><div className="rv-slices">{slices.map(([plane, slice]) => <figure key={plane} className="rv-slice"><SliceCanvas label={`Illustrative ${plane} slice${showHeat ? " with heat overlay" : ""}`} slice={slice} showHeat={showHeat}/><figcaption>{plane}</figcaption></figure>)}</div>
    </article>}
  </section>;
}

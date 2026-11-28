import { useEffect, useMemo, useRef, useState } from "react";
import { Brain, Crosshair, Layers, Maximize2, ScanLine, Target, X } from "lucide-react";
import { getReportVisual } from "../services/participantRepository.js";
import { PLANES, PLANE_AXES, TISSUES, midpoint, locationKey, effectMagnitude, locationLabel, directionLabel, nearbyEffects, mriFinding, sliceHit } from "./mriPresentation.js";
import "./mriResults.css";

const AXIAL = 2;
const DEFAULT_DISPLAY = { zoom: 1, brightness: 1, contrast: 1, opacity: .85, overlay: true, pan: [0, 0] };
const VOLUME_NAMES = { original: "Original scan", gray: "Gray matter", tissue: "Tissue segmentation", influence: "Model influence" };
const imgSrc = image => `data:image/png;base64,${image}`;
const formatVolume = value => Number.isFinite(value) ? new Intl.NumberFormat(undefined, { maximumFractionDigits: 1 }).format(value) : "Unavailable";

function useMRIData(id, loader, params, enabled = true) {
  const [loaded, setLoaded] = useState(null);
  const key = JSON.stringify(params);
  useEffect(() => {
    if (!enabled) return;
    const controller = new AbortController();
    (loader || getReportVisual)(id, JSON.parse(key), controller.signal).then(data => {
      if (!controller.signal.aborted) setLoaded({ key, data });
    }).catch(() => {
      if (!controller.signal.aborted) setLoaded({ key, data: null });
    });
    return () => controller.abort();
  }, [id, loader, key, enabled]);
  return enabled && loaded?.key === key ? loaded.data : undefined;
}

function Heading({ title, icon: Icon, help, children }) {
  return <header className="eeg-card-header"><div><Icon size={23} strokeWidth={1.75} aria-hidden="true"/><h3>{title}</h3>
    {help && <details className="eeg-info"><summary aria-label={`About ${title.toLowerCase()}`}>i</summary><div>{help}</div></details>}
  </div>{children}</header>;
}

function Slice({ id, loader, mode, volume, axis, position, primary, settings, selected, onExpand, onPosition, onEffect, onPan, interactive, crosshairs }) {
  const request = useMRIData(id, loader, { kind: "mri", mode, plane: PLANES[axis].toLowerCase(), index: position[axis] });
  const frame = useRef(null);
  const drag = useRef(null);
  const [h, v] = PLANE_AXES[axis];
  const [zoom, pan] = primary && interactive ? [settings.zoom, settings.pan] : [1, [0, 0]];
  const coordinates = (voxel, i, invert = false) => `${100 * (invert ? 1 - ((voxel[i] + .5) / volume.shape[i]) : (voxel[i] + .5) / volume.shape[i])}%`;
  const emphasis = settings.overlay && selected?.voxel[axis] === position[axis] && request?.effects?.some(point => locationKey(point.voxel) === locationKey(selected.voxel));
  function down(event) {
    if (zoom === 1 || !interactive || event.button !== 0) return;
    drag.current = { start: [event.clientX, event.clientY], origin: pan, moved: false };
    event.currentTarget.setPointerCapture(event.pointerId);
  }
  function move(event) {
    if (!drag.current) return;
    const { start, origin } = drag.current;
    const offset = [event.clientX - start[0], event.clientY - start[1]];
    if (Math.hypot(...offset) < 4 && !drag.current.moved) return;
    drag.current.moved = true;
    const rect = event.currentTarget.getBoundingClientRect();
    onPan(offset.map((delta, i) => {
      const limit = (i === 0 ? rect.width : rect.height) * (zoom - 1) / 2;
      return Math.max(-limit, Math.min(limit, delta + origin[i]));
    }));
  }
  function click(event) {
    const wasPanned = drag.current?.moved;
    drag.current = null;
    if (wasPanned) return;
    if (primary && !frame.current) return;
    const voxel = sliceHit(event, frame.current.getBoundingClientRect(), axis, volume, position);
    const effect = settings.overlay && request?.effects?.find(point => locationKey(point.voxel) === locationKey(voxel));
    if (effect) onEffect(effect);
    else if (!primary) onExpand(axis);
    else if (interactive) onPosition(voxel);
  }
  function keys(event) {
    const direction = { ArrowLeft: [h, -1], ArrowRight: [h, 1], ArrowDown: [v, -1], ArrowUp: [v, 1] }[event.key];
    if (!direction || !interactive) return;
    event.preventDefault();
    const [dim, delta] = direction;
    onPosition(position.map((n, i) => i === dim ? Math.max(0, Math.min(volume.shape[i] - 1, n + delta)) : n));
  }
  return <figure className={`mri-slice ${primary ? "mri-slice-primary" : ""}`}>
    <div className="mri-slice-area">
      {request ? <div className="mri-plane" style={{ "--plane-aspect": request.aspect }}>
        <button className="mri-plane-target" type="button" aria-label={primary ? `${PLANES[axis]} image` : `Expand ${PLANES[axis].toLowerCase()} view`}
          onClick={event => event.detail === 0 ? onExpand(axis) : click(event)} onKeyDown={keys}
          onPointerDown={down} onPointerMove={move} onPointerCancel={() => { drag.current = null; }}>
          <span className="mri-plane-frame" ref={frame} style={{ transform: `translate(${pan[0]}px, ${pan[1]}px) scale(${zoom})` }}>
            <img src={imgSrc(request.image)} alt="" draggable="false" style={{ filter: mode === "tissue" ? undefined : `brightness(${settings.brightness}) contrast(${settings.contrast})` }}/>
            {settings.overlay && request.overlay && <img className="mri-overlay" src={imgSrc(request.overlay)} alt="" draggable="false" style={{ opacity: settings.opacity }}/>}
            {crosshairs && <><i className="mri-cross-h" style={{ top: coordinates(position, v, true) }}/><i className="mri-cross-v" style={{ left: coordinates(position, h) }}/></>}
            {emphasis && <i className="mri-target-ring" style={{ left: coordinates(selected.voxel, h), top: coordinates(selected.voxel, v, true) }}/>}
          </span>
        </button>
        {request.directions?.map((label, i) => <span key={i} className={`mri-direction mri-side-${i}`}>{label}</span>)}
      </div> : <div className="mri-slice-empty" role="status">{request === undefined ? "Loading slice…" : "Slice unavailable"}</div>}
    </div>
    <figcaption><button type="button" aria-pressed={primary} onClick={() => onExpand(axis)}>
      {PLANES[axis]} <span>· Index {position[axis]}</span>
    </button></figcaption>
  </figure>;
}

function Planes({ axis, onExpand, ...props }) {
  const other = [AXIAL, 1, 0].filter(plane => plane !== axis);
  return <div className="mri-planes">
    <Slice key={axis} {...props} axis={axis} primary onExpand={onExpand}/>
    <div className="mri-planes-secondary">{other.map(plane => <Slice key={plane} {...props} axis={plane} onExpand={onExpand}/>)}</div>
  </div>;
}

function OverlayControls({ settings, update }) {
  return <div className="mri-overlay-controls">
    <label><input type="checkbox" checked={settings.overlay} onChange={e => update("overlay", e.target.checked)}/> Model influence overlay</label>
    <label>Opacity <input type="range" aria-label="Overlay opacity" min="0" max="1" step=".05"
      disabled={!settings.overlay} value={settings.opacity} onChange={e => update("opacity", +e.target.value)}/></label>
  </div>;
}

function ViewerDialog({ id, loader, spec, summary, position, selected, opacity, overlay, onClose }) {
  const dialog = useRef(null);
  const initialMode = spec.gray ? spec.gray.influence && summary?.features?.length ? "influence" : "gray" : spec.original ? "original" : "tissue";
  const [mode, setMode] = useState(initialMode);
  const [cursor, setCursor] = useState(position);
  const [axis, setAxis] = useState(AXIAL);
  const [settings, setSettings] = useState({ ...DEFAULT_DISPLAY, opacity, overlay });
  const [highlight, setHighlight] = useState(selected);
  useEffect(() => { dialog.current.showModal(); }, []);
  const key = mode === "influence" ? "gray" : mode;
  const volume = spec[key];
  const update = (name, value) => setSettings(old => ({ ...old, [name]: value, ...(name === "zoom" ? { pan: [0, 0] } : {}) }));
  function changeMode(next) {
    const grid = next === "influence" ? "gray" : next;
    const nativePair = [key, grid].every(name => name === "original" || name === "tissue");
    if (grid !== key && !nativePair) setCursor(grid === "gray" ? summary?.representative || midpoint(spec.gray) : midpoint(spec[grid]));
    setMode(next);
    setHighlight(null);
    update("zoom", 1);
  }
  return <dialog className="mri-dialog" ref={dialog} aria-labelledby="mri-viewer-title" onClose={onClose}>
    <div className="mri-dialog-heading"><h3 id="mri-viewer-title">MRI viewer</h3>
      <button type="button" aria-label="Close MRI viewer" autoFocus onClick={() => dialog.current.close()}><X size={20}/></button></div>
    <div className="mri-dialog-modes" role="group" aria-label="MRI display mode">
      {Object.entries(VOLUME_NAMES).filter(([name]) => name === "influence" ? spec.gray?.influence && summary?.features?.length : spec[name]).map(([name, label]) =>
        <button key={name} type="button" aria-pressed={mode === name} onClick={() => changeMode(name)}>{label}</button>)}
    </div>
    <div className="mri-dialog-view"><p className="mri-space">{volume.space} · {volume.orientation || "RAS+"}{volume.sampling_stride?.some(step => step > 1) && " · Sampled display grid"}</p>
      <Planes id={id} loader={loader} mode={key} volume={volume} axis={axis} position={cursor} selected={highlight}
        settings={{ ...settings, overlay: mode === "influence" && settings.overlay }} interactive crosshairs
        onExpand={next => { setAxis(next); update("zoom", 1); }} onPosition={setCursor}
        onEffect={point => { setHighlight(point); setCursor(point.voxel); }} onPan={pan => update("pan", pan)}/>
    </div>
    <div className="mri-advanced-controls">
      <label>{PLANES[axis]} slice <input type="range" min="0" max={volume.shape[axis]-1} value={cursor[axis]}
        onChange={e => setCursor(cursor.map((n, i) => i === axis ? +e.target.value : n))}/></label>
      {[[ "Zoom", "zoom", 1, 3 ], [ "Brightness", "brightness", .55, 1.65 ], [ "Contrast", "contrast", .45, 2 ]].map(([label, name, min, max]) =>
        <label key={name}>{label} <input type="range" min={min} max={max} step=".05" value={settings[name]} onChange={e => update(name, +e.target.value)}/></label>)}
      {settings.zoom > 1 && <div className="mri-pan-buttons" role="group" aria-label="Pan image">
        {[["←","left",0,-1],["→","right",0,1],["↑","up",1,-1],["↓","down",1,1]].map(([symbol,name,i,delta]) =>
          <button key={name} type="button" aria-label={`Pan ${name}`} onClick={() => update("pan", settings.pan.map((n, j) => i === j ? Math.max(-80, Math.min(80, n + delta * 12)) : n))}>{symbol}</button>)}
      </div>}
      <button type="button" onClick={() => {
        setCursor(key === "gray" ? summary?.representative || midpoint(volume) : midpoint(volume));
        setHighlight(null); setSettings(DEFAULT_DISPLAY); setAxis(AXIAL);
      }}>Reset view</button>
    </div>
    {mode === "influence" && <OverlayControls settings={settings} update={update}/>}
  </dialog>;
}

function TissueComposition({ id, loader, spec, composition, tiv }) {
  const [isolate, setIsolate] = useState(0);
  const index = spec ? midpoint(spec)[AXIAL] : 0;
  const request = useMRIData(id, loader, { kind: "mri", mode: "tissue", plane: "axial", index, tissue: isolate }, Boolean(spec));
  const total = composition === undefined ? tiv : composition?.tiv_cm3;
  const volumes = composition?.volumes_cm3;
  return <article className="eeg-card mri-tissue">
    <Heading title="Brain tissue composition" icon={ScanLine}
      help="Volumes come from native-space tissue probabilities. Percentages use total intracranial volume. The image shows the most likely tissue at each displayed voxel."/>
    <div className="mri-tissue-body">
      <figure className="mri-tissue-image">
        {request ? <img src={imgSrc(request.image)} style={{ aspectRatio: request.aspect }} alt={isolate ? `${TISSUES[isolate - 1].label} segmentation` : "Axial tissue segmentation"}/>
          : <div className="mri-tissue-empty">{spec && request === undefined ? "Loading segmentation…" : "Segmentation unavailable"}</div>}
        <figcaption>{isolate ? TISSUES[isolate - 1].label : "Tissue segmentation"}</figcaption>
      </figure>
      <div className="mri-tissue-data">
        {Number.isFinite(total) && <div className="mri-tiv"><span>Total intracranial volume</span><strong>{formatVolume(total)} cm³</strong></div>}
        {volumes || spec ? <div className="mri-tissue-legend">{TISSUES.map(({ key, label, color }, i) => {
          const value = volumes?.[key], percent = Number.isFinite(value) && total > 0 ? `${(100 * value / total).toFixed(1)}%` : null;
          return <button type="button" key={key} disabled={!spec} style={{ "--tissue": color }} aria-pressed={isolate === i + 1}
            onClick={() => setIsolate(isolate === i + 1 ? 0 : i + 1)}>
            <i aria-hidden="true"/><span><b>{label}</b>{Number.isFinite(value) && <small>{formatVolume(value)} cm³</small>}</span>
            {percent && <strong>{percent}</strong>}
          </button>;
        })}</div> : <p className="mri-muted">Tissue measurements unavailable.</p>}
        {volumes && total > 0 && <div className="mri-tissue-bar" aria-hidden="true">{TISSUES.map(({ key, color }) =>
          <i key={key} style={{ width: `${100 * volumes[key] / total}%`, background: color }}/>)}</div>}
      </div>
    </div>
  </article>;
}

function Features({ features, selected, onSelect, summary }) {
  const maximum = Math.max(...features.map(point => Math.abs(point.effect)), 1e-10);
  return <article className="eeg-card mri-features">
    <Heading title="Influential structural features" icon={Layers}
      help="The bars show image-related changes in the MRI model score relative to zero standardized image features. Non-imaging inputs stay fixed. The overview uses a different reference and unit."/>
    {features.length ? <>
      <div className="eeg-directions"><span>← Away from ADHD pattern</span><span>Toward ADHD pattern →</span></div>
      <div className="mri-feature-rows">{features.map(point => <button key={locationKey(point.voxel)} type="button" className="mri-feature"
        aria-pressed={selected && locationKey(point.voxel) === locationKey(selected.voxel) ? true : false}
        title={`${point.effect} · ${summary?.unit || "MRI branch score difference"}`} onClick={() => onSelect(point)}>
        <span><b>Gray matter</b><small>{locationLabel(point)}</small></span>
        <span className="eeg-pattern-track" aria-hidden="true"><i data-positive={point.effect > 0} style={{ width: `${50 * Math.abs(point.effect) / maximum}%` }}/></span>
        <span className="eeg-delta">{effectMagnitude(point.effect)}</span>
      </button>)}</div>
    </> : <p className="mri-muted">Spatial model effects are unavailable.</p>}
  </article>;
}

export default function MRIResults({ id, loader, spec = {}, composition, tiv, preview }) {
  const mode = spec.gray ? "gray" : spec.original ? "original" : "tissue";
  const volume = spec[mode];
  const summary = useMRIData(id, loader, { kind: "mri-summary" }, Boolean(spec.gray?.influence));
  const features = useMemo(() => nearbyEffects(summary?.features), [summary]);
  const finding = mriFinding(features);
  const [position, setPosition] = useState(null);
  const [selected, setSelected] = useState(null);
  const [axis, setAxis] = useState(AXIAL);
  const [settings, setSettings] = useState(DEFAULT_DISPLAY);
  const [expanded, setExpanded] = useState(false);
  const openButton = useRef(null);
  const cursor = position || summary?.representative || (volume ? midpoint(volume) : null);
  const highlight = selected || features.find(point => locationKey(point.voxel) === locationKey(cursor));
  function select(point) {
    setSelected(point);
    setPosition(point.voxel);
    setSettings(old => ({ ...old, overlay: true, opacity: old.opacity || DEFAULT_DISPLAY.opacity }));
  }
  return <section className="m3-section eeg-results mri-results" id="m3-mri">
    <h2 className="eeg-section-title"><span><Brain size={25} aria-hidden="true"/></span>MRI analysis</h2>
    {preview && <p className="mri-preview-note">Development preview · Template anatomy and tissue display with illustrative spatial effects</p>}
    <article className="eeg-card mri-map-card">
      <Heading title="Structural influence map" icon={Crosshair}
        help="Colored voxels show image-related effects with non-imaging inputs fixed. Standardized effects appear on the aligned gray-matter grid. Coordinates use that grid’s affine.">
        {volume && <button type="button" className="mri-open" ref={openButton} onClick={() => setExpanded(true)}><Maximize2 size={16}/> Open full viewer</button>}
      </Heading>
      {volume ? <>
        <div className="mri-main-viewer">
          <Planes id={id} loader={loader} mode={mode} volume={volume} axis={axis} position={cursor} selected={highlight}
            settings={settings} crosshairs={Boolean(selected)} onExpand={setAxis} onEffect={select}/>
          <aside className="mri-annotation">
            <h4>Highlighted location</h4>
            {highlight ? <div className="mri-location">
              <strong><i data-positive={highlight.effect > 0}/>{locationLabel(highlight)}</strong>
              <small>Gray-matter measurement{highlight.world?.[0] && Math.abs(highlight.world[0]) >= .5 ? ` · ${highlight.world[0] < 0 ? "Left" : "Right"}` : ""}</small>
              <span>{directionLabel(highlight.effect)} <b title={String(highlight.effect)}>{effectMagnitude(highlight.effect)}</b></span>
            </div> : <p>{features.length ? "Select a structural feature to locate it." : "Structural influence data unavailable."}</p>}
            {!!features.length && <div className="mri-legend">
              <div><i data-positive="true"/><p><b>Toward ADHD pattern</b><small>Structural measurements that shifted the model toward ADHD.</small></p></div>
              <div><i data-positive="false"/><p><b>Away from ADHD pattern</b><small>Structural measurements that shifted the model away from ADHD.</small></p></div>
            </div>}
          </aside>
        </div>
        <div className="mri-map-footer">
          <small>{volume.space} · {volume.orientation || "RAS+"} · Zero-based display indices</small>
          {!!features.length && <OverlayControls settings={settings} update={(name, value) => setSettings(old => ({ ...old, [name]: value }))}/>}
        </div>
      </> : <p className="mri-muted" role="status">No MRI slices are stored for this report.</p>}
    </article>
    <div className="mri-lower"><TissueComposition id={id} loader={loader} spec={spec.tissue} composition={composition} tiv={tiv}/>
      <Features features={features} selected={highlight} onSelect={select} summary={summary}/></div>
    {finding && <aside className="eeg-key-finding"><Target size={25} aria-hidden="true"/><h3>Key finding</h3><p>{finding}</p></aside>}
    {expanded && <ViewerDialog id={id} loader={loader} spec={spec} summary={summary} position={cursor} selected={highlight}
      opacity={settings.opacity} overlay={settings.overlay} onClose={() => { setExpanded(false); openButton.current?.focus(); }}/>}
  </section>;
}

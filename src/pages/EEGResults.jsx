import { useEffect, useId, useMemo, useRef, useState } from "react";
import { Activity, ChartNoAxesColumnIncreasing, Layers, Target } from "lucide-react";
import { getReportVisual } from "../services/participantRepository.js";
import { CONDITION_NAMES, EEG_BANDS, MAP_GRADIENT, eegExplanation, fractionLabel, keyFinding, mapColor, powerLimit, scalpField } from "./eegPresentation.js";
import "./eegResults.css";

const fieldSize = 144;
const emptyValues = {};
const title = word => word[0].toUpperCase() + word.slice(1);
const bandRange = (bands, band) => bands?.[band]?.length === 2 ? `${bands[band].join("–")} Hz` : null;

function Info({ label, children }) {
  return <details className="eeg-info">
    <summary aria-label={label}>i</summary>
    <div>{children}</div>
  </details>;
}

function CardHeading({ icon: Icon, children, explanation, extra }) {
  return <header className="eeg-card-header">
    <div><Icon aria-hidden="true" size={23} strokeWidth={1.8}/><h3>{children}</h3>
      {explanation && <Info label={`About ${children.toLowerCase()}`}>{explanation}</Info>}
    </div>
    {extra}
  </header>;
}

function ElectrodeTooltip({ id, sensor, measurement, band }) {
  const relative = measurement?.relative?.[band];
  const status = { excluded: "Excluded", reference: "Reference channel", accepted: "Measurement unavailable" };
  return <div id={id} role="tooltip" className="eeg-electrode-tooltip">
    <strong>{sensor.id} · {title(band)}</strong>
    {Number.isFinite(relative) && <span>{fractionLabel(relative)} relative power</span>}
    <small>{Number.isFinite(relative) ? "Measured" : status[sensor.status] || "Unavailable"}</small>
  </div>;
}

function ScalpMap({ band, bands, values, summary, sensors, limit, selected, inspected, focused, tooltipId,
  onSelect, onHover, onFocus, onDismiss }) {
  const canvas = useRef(null);
  const map = useRef(null);
  const field = useMemo(() => scalpField(sensors, values, band, fieldSize), [sensors, values, band]);
  useEffect(() => {
    const ctx = canvas.current?.getContext("2d");
    if (!ctx) return;
    const bitmap = ctx.createImageData(fieldSize, fieldSize);
    field?.forEach((power, index) => {
      if (Number.isFinite(power)) bitmap.data.set([...mapColor(power / limit), 255], index * 4);
    });
    ctx.putImageData(bitmap, 0, 0);
  }, [field, limit]);

  const activeId = inspected?.band === band ? inspected.id : null;
  const focusId = focused?.band === band ? focused.id : null;
  const tabStop = focusId || selected?.id || sensors.find(sensor => sensor.status === "accepted")?.id || sensors[0]?.id;
  function onKey(event, sensor) {
    const direction = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[event.key];
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      onSelect(sensor.id, band);
    } else if (event.key === "Escape") {
      onDismiss();
    } else if (direction) {
      event.preventDefault();
      let nearest = null, rank = Infinity;
      for (const candidate of sensors) {
        const x = candidate.x - sensor.x, y = candidate.y - sensor.y;
        const along = x * direction[0] + y * direction[1];
        const score = Math.hypot(x, y) + Math.abs(x * direction[1] - y * direction[0]);
        if (along > .01 && score < rank) { nearest = candidate; rank = score; }
      }
      if (nearest) map.current?.querySelector(`[data-electrode="${CSS.escape(nearest.id)}"]`)?.focus();
    }
  }

  return <figure className="eeg-topography" aria-label={`${title(band)} scalp map`}>
    <div className="eeg-headmap" ref={map}>
      <canvas ref={canvas} width={fieldSize} height={fieldSize} aria-hidden="true"/>
      <svg viewBox="0 0 100 100" aria-label={`${title(band)} scalp electrodes, nose at top`}>
        <circle cx="50" cy="50" r="44" fill="none" stroke="#233e37" strokeWidth="1"/>
        <path d="M43 6.6 50 0.6l7 6M6.2 42c-4.2-.4-4.6 1.7-4.6 4.1v8.4c0 2.4 0 4.2 4.6 4.1m87.6-16.6c4.2-.4 4.6 1.7 4.6 4.1v8.4c0 2.4 0 4.2-4.6 4.1" fill="none" stroke="#233e37" strokeWidth="1" strokeLinejoin="round"/>
        <text x="1" y="68" fontSize="4">L</text><text x="95" y="68" fontSize="4">R</text>
        {sensors.map(sensor => {
          const measured = Number.isFinite(values[sensor.id]?.relative?.[band]);
          const marked = activeId === sensor.id || selected?.id === sensor.id;
          return <g key={sensor.id} transform={`translate(${sensor.x * 100} ${sensor.y * 100})`}>
            <circle r={marked ? 1.65 : .84} fill={marked || !measured ? "#fff" : "#19332d"} stroke="#19332d" strokeWidth={marked ? .72 : .32} aria-hidden="true"/>
            <circle className="eeg-electrode" r="2.2" fill="transparent" role="button"
              data-electrode={sensor.id} tabIndex={tabStop === sensor.id ? 0 : -1}
              aria-label={`${sensor.id}, ${title(band)}, ${measured ? "measured" : sensor.status === "accepted" ? "unavailable" : sensor.status}`}
              aria-pressed={selected?.id === sensor.id}
              aria-describedby={activeId === sensor.id ? tooltipId : undefined}
              onPointerEnter={event => { if (event.pointerType !== "touch") onHover(sensor.id, band, true); }}
              onPointerLeave={() => onHover(sensor.id, band, false)}
              onFocus={() => onFocus(sensor.id, band, true)} onBlur={() => onFocus(sensor.id, band, false)}
              onClick={() => onSelect(sensor.id, band)} onKeyDown={event => onKey(event, sensor)}/>
          </g>;
        })}
      </svg>
    </div>
    <figcaption><strong>{title(band)}</strong><span>{bandRange(bands, band)}</span>
      <small className="eeg-chip" title={field ? "Mean relative power across accepted electrodes" : "Spatial interpolation is unavailable"}>{fractionLabel(summary?.[band]?.relative)}</small>
      {!field && <small className="eeg-map-unavailable">Map unavailable</small>}
    </figcaption>
  </figure>;
}

function Scale({ limit }) {
  return <aside className="eeg-scale" aria-label={`Shared relative power scale, 0 to ${fractionLabel(limit)}`}>
    <strong>Relative power</strong>
    <div className="eeg-scale-body">
      <i style={{ "--eeg-colors": MAP_GRADIENT }} aria-hidden="true"/>
      <div>{[1, .75, .5, .25, 0].map(tick => <span key={tick}>{fractionLabel(tick * limit)}</span>)}</div>
    </div>
  </aside>;
}

function BandPower({ data, condition, loading, failed }) {
  const summary = data?.summary?.[condition];
  return <article className="eeg-card eeg-power">
    <CardHeading icon={ChartNoAxesColumnIncreasing} explanation="Mean across accepted electrodes. Each fraction is band power divided by total power from 1 to 30 Hz. The fractions need not add to 100%.">Frequency-band power</CardHeading>
    {summary ? <>
      <div className="eeg-power-rows">
        {EEG_BANDS.map(band => {
          const measurement = summary[band];
          const value = measurement?.relative;
          return <div className="eeg-power-row" key={band}>
            <div><strong>{title(band)}</strong><span>{bandRange(data.bands, band)}</span></div>
            <div className="eeg-power-track" aria-hidden="true"><i style={{ width: `${Math.min(1, value ?? 0) * 100}%` }}/></div>
            <strong title={measurement ? `${measurement.electrodes} electrodes with usable measurements` : undefined}>{fractionLabel(value)}</strong>
          </div>;
        })}
      </div>
    </> : <p className="eeg-unavailable">{loading ? "Loading frequency-band power…" : failed ? "Could not load band-power measurements. Retry above." : "No stored band-power summary."}</p>}
  </article>;
}

function Influence({ explanation }) {
  const { patterns, reference, unit } = explanation;
  const max = Math.max(...patterns.map(row => Math.abs(row.delta)), 1e-10);
  return <article className="eeg-card eeg-patterns">
    <CardHeading icon={Layers} explanation={patterns.length > 0 && <>{reference} The original eyes-closed score minus the score after omission gives each effect. The overview uses calibrated log-odds against a development reference. EEG pattern effects do not sum to the overall EEG contribution.</>}>Influential EEG patterns</CardHeading>
    {patterns.length > 0 ? <>
      <div className="eeg-directions"><span>← Away from ADHD pattern</span><span>Toward ADHD pattern →</span></div>
      <div className="eeg-pattern-rows">
        {patterns.map(({ label, delta }) => {
          const magnitude = Math.abs(delta);
          const value = magnitude < .0005 ? magnitude.toExponential(1) : magnitude.toFixed(3);
          return <div className="eeg-pattern-row" key={label}>
            <strong>{label}</strong>
            <div className="eeg-pattern-track" aria-hidden="true"><i data-positive={delta > 0} style={{ width: `${50 * magnitude / max}%` }}/></div>
            <span className="eeg-delta" title={`${delta} ${unit}`}>{delta > 0 ? "+" : "−"}{value}</span>
          </div>;
        })}
      </div>
    </> : <p className="eeg-unavailable">No validated EEG model effects are stored for this report.</p>}
  </article>;
}

export default function EEGResults({ id, loader, visual, sensitivity }) {
  const [data, setData] = useState(null);
  const available = Boolean(visual);
  const [loading, setLoading] = useState(available);
  const [failed, setFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [condition, setCondition] = useState("EC");
  const [selected, setSelected] = useState(null);
  const [hovered, setHovered] = useState(null);
  const [focused, setFocused] = useState(null);
  const tooltipId = useId();
  useEffect(() => {
    setData(null);
    setFailed(false);
    setLoading(available);
    if (!available) return;
    const controller = new AbortController();
    (loader || getReportVisual)(id, { kind: "eeg" }, controller.signal).then(payload => {
      if (!controller.signal.aborted) { setData(payload); setLoading(false); }
    }).catch(() => { if (!controller.signal.aborted) { setFailed(true); setLoading(false); } });
    return () => controller.abort();
  }, [id, loader, available, attempt]);
  const current = data?.conditions?.[condition] ? condition : Object.keys(data?.conditions ?? {})[0];
  const values = data?.conditions?.[current] ?? emptyValues;
  const sensors = useMemo(() => (data?.sensors ?? []).filter(s => Number.isFinite(s.x) && Number.isFinite(s.y)), [data]);
  const limit = useMemo(() => powerLimit(data?.conditions ?? {}), [data]);
  const explanation = useMemo(() => eegExplanation(sensitivity), [sensitivity]);
  const finding = keyFinding(explanation.patterns);
  const inspected = hovered || focused || selected;
  const sensor = sensors.find(item => item.id === inspected?.id);
  function inspect(setInspection, id, band, active) {
    setInspection(previous => active ? { id, band } : previous?.id === id && previous.band === band ? null : previous);
  }

  return <section className="m3-section eeg-results" id="m3-eeg">
    <h2 className="eeg-section-title"><span><Activity aria-hidden="true" size={25}/></span>EEG analysis</h2>
    <article className="eeg-card eeg-scalp-card">
      <CardHeading icon={Activity} explanation="Both conditions share one scale. Color between electrodes is interpolated. Neutral shading indicates insufficient coverage, and pale markers indicate an unavailable, excluded, or reference channel. Warm colors show higher power. Model effects use the original eyes-closed inputs." extra={current && <div className="eeg-condition-control" role="group" aria-label="Recording condition">
        {Object.entries(CONDITION_NAMES).map(([key, name]) => <button type="button" key={key} aria-pressed={current === key} disabled={!data.conditions[key]} onClick={() => setCondition(key)}>{name}</button>)}
      </div>}>Scalp activity maps</CardHeading>
      {current ? <>
      <div className="eeg-maps-layout">
        <div className="eeg-maps">
          {EEG_BANDS.map(band => <ScalpMap key={band} band={band} bands={data.bands} values={values} summary={data.summary?.[current]}
            sensors={sensors} limit={limit} selected={selected} inspected={inspected} focused={focused} tooltipId={tooltipId}
            onSelect={(id, band) => setSelected({ id, band })}
            onHover={(id, band, active) => inspect(setHovered, id, band, active)}
            onFocus={(id, band, active) => inspect(setFocused, id, band, active)}
            onDismiss={() => { setSelected(null); setHovered(null); setFocused(null); }}/>) }
        </div>
        <Scale limit={limit}/>
      </div>
      <div className="eeg-inspection-slot">{sensor && <ElectrodeTooltip id={tooltipId} sensor={sensor}
        measurement={values[sensor.id]} band={inspected.band}/>}</div>
      </> : <div className="eeg-unavailable" role="status" style={{minHeight: loading ? "180px" : undefined}}>{loading ? "Loading EEG measurements…" : failed ? "Could not load EEG measurements." : "No scalp measurements are stored for this report."}{failed && <button type="button" className="secondary-button" onClick={() => setAttempt(n=>n+1)}>Retry measurements</button>}</div>}
    </article>
    <div className="eeg-lower">
      <BandPower data={data} condition={current} loading={loading} failed={failed}/>
      <Influence explanation={explanation}/>
    </div>
    {finding && <aside className="eeg-key-finding"><Target aria-hidden="true" size={25}/><h3>Key finding</h3><p>{finding}</p></aside>}
  </section>;
}

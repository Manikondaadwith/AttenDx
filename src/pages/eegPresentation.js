export const EEG_BANDS = ["delta", "theta", "alpha", "beta"];
export const CONDITION_NAMES = { EC: "Eyes closed", EO: "Eyes open" };
export const PALETTE = [[37, 36, 120], [32, 106, 199], [46, 187, 217], [126, 222, 174], [247, 224, 100], [239, 130, 56], [161, 36, 34]];
export const MAP_GRADIENT = PALETTE.map(rgb => `rgb(${rgb.join(",")})`).join(", ");
export const fractionLabel = value => Number.isFinite(value) ? `${(value * 100).toFixed(1)}%` : "Unavailable";

export function powerLimit(conditions) {
  let highest = 0;
  for (const values of Object.values(conditions)) {
    for (const item of Object.values(values)) {
      for (const value of Object.values(item.relative ?? {})) {
        if (Number.isFinite(value)) highest = Math.max(value, highest);
      }
    }
  }
  // One rounded upper bound across the report's bands and recording conditions.
  const step = highest > .2 ? .1 : highest > .05 ? .025 : .01;
  return Math.max(step, Math.ceil(highest / step - 1e-12) * step);
}

function cross(origin, first, second) {
  return (first.x - origin.x) * (second.y - origin.y) - (first.y - origin.y) * (second.x - origin.x);
}

function convexHull(points) {
  const sorted = [...points].sort((a, b) => a.x - b.x || a.y - b.y);
  function edge(candidates) {
    const result = [];
    for (const point of candidates) {
      while (result.length > 1 && cross(result.at(-2), result.at(-1), point) <= 0) result.pop();
      result.push(point);
    }
    return result.slice(0, -1);
  }
  return [...edge(sorted), ...edge(sorted.reverse())];
}

export function scalpField(sensors, values, band, size = 144) {
  const electrodes = sensors
    .filter(sensor => sensor.status === "accepted" && Number.isFinite(values[sensor.id]?.relative?.[band]))
    .map(sensor => ({ ...sensor, value: values[sensor.id].relative[band] }));
  const hull = convexHull(electrodes);
  if (hull.length < 3) return null;

  // A regularized inverse-distance interpolant stays within observed power bounds.
  // Mask extrapolation past the measured hull and large gaps in electrode coverage.
  const field = new Float32Array(size * size).fill(NaN);
  const pixel = { x: 0, y: 0 };
  for (let y = 0; y < size; y++) {
    pixel.y = (y + .5) / size;
    for (let x = 0; x < size; x++) {
      pixel.x = (x + .5) / size;
      if ((pixel.x - .5) ** 2 + (pixel.y - .5) ** 2 > .44 ** 2) continue;
      if (hull.some((point, i) => cross(point, hull[(i + 1) % hull.length], pixel) < -1e-10)) continue;
      let sum = 0, weights = 0, closest = Infinity;
      for (const point of electrodes) {
        const distance = (pixel.x - point.x) ** 2 + (pixel.y - point.y) ** 2;
        closest = Math.min(closest, distance);
        if (distance > .22 ** 2) continue;
        const taper = 1 - distance / .22 ** 2;
        const weight = taper ** 2 / (.0025 + distance);
        sum += point.value * weight;
        weights += weight;
      }
      if (weights && closest <= .15 ** 2) field[y * size + x] = sum / weights;
    }
  }
  return field;
}

export function mapColor(fraction) {
  const index = Math.max(0, Math.min(1, fraction)) * (PALETTE.length - 1);
  const lo = Math.min(PALETTE.length - 2, Math.floor(index));
  const amount = index - lo;
  return PALETTE[lo].map((low, channel) => Math.round(low + amount * (PALETTE[lo + 1][channel] - low)));
}

export function eegExplanation(sensitivity) {
  const legacy = Array.isArray(sensitivity);
  const knownMethod = sensitivity?.method === "frozen_feature_omission" && sensitivity?.condition === "EC";
  const patterns = (legacy ? sensitivity : knownMethod ? sensitivity.patterns ?? [] : [])
    .filter(entry => typeof entry?.label === "string" && Number.isFinite(entry.delta) && Math.abs(entry.delta) > 1e-10)
    .sort((a, b) => Math.abs(b.delta) - Math.abs(a.delta))
    .slice(0, 4);
  return {
    patterns,
    reference: legacy ? "Each region is treated as missing using the fitted EEG transformations." : knownMethod ? sensitivity.reference : "",
    unit: "combined model score units",
  };
}

export function keyFinding(patterns) {
  if (!patterns.length) return null;
  const [first, second] = patterns;
  const direction = delta => delta > 0 ? "toward" : "away from";
  if (!second) return `${first.label} had the strongest effect ${direction(first.delta)} the ADHD pattern.`;
  if (Math.sign(first.delta) === Math.sign(second.delta)) {
    return `${first.label} and ${second.label.toLowerCase()} had the strongest effects ${direction(first.delta)} the ADHD pattern.`;
  }
  return `${first.label} had the strongest effect ${direction(first.delta)} the ADHD pattern, while ${second.label.toLowerCase()} shifted the score in the opposite direction.`;
}

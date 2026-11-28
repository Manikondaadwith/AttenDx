export const PLANES = ["Sagittal", "Coronal", "Axial"];
export const PLANE_AXES = [[1, 2], [0, 2], [0, 1]];
export const TISSUES = [
  { key: "gm", label: "Gray matter", color: "#427f68" },
  { key: "wm", label: "White matter", color: "#aed5b2" },
  { key: "csf", label: "Cerebrospinal fluid", color: "#dfc69c" },
];

export const midpoint = volume => volume.shape.map(n => Math.floor(n / 2));
export const locationKey = voxel => voxel.join(",");
export function effectMagnitude(value) {
  const raw = Math.abs(value) < .0005 ? Math.abs(value).toExponential(2) : Math.abs(value).toFixed(3);
  return `${value < 0 ? "−" : "+"}${raw}`;
}
const coordinate = n => (Math.abs(n) < .05 ? 0 : n).toFixed(1).replace(/\.0$/, "").replace("-", "−");
export const worldLabel = world => world?.map(coordinate).join(", ");
export const locationLabel = point => point.world ? `(${worldLabel(point.world)}) mm` : `Voxel (${point.voxel.join(", ")})`;
export const directionLabel = effect => effect > 0 ? "Toward ADHD pattern" : "Away from ADHD pattern";

export function nearbyEffects(features) {
  return (features || []).filter(point => Number.isFinite(point.effect) && point.effect !== 0
    && point.voxel?.length === 3 && point.voxel.every(Number.isInteger))
    .sort((a, b) => Math.abs(b.effect) - Math.abs(a.effect)).slice(0, 4);
}

export function mriFinding(features) {
  const [first, ...others] = features;
  if (!first) return null;
  const opposite = others.find(point => Math.sign(point.effect) !== Math.sign(first.effect));
  const direction = first.effect > 0 ? "toward" : "away from";
  const location = first.world ? locationLabel(first) : locationLabel(first).toLowerCase();
  return `The strongest mapped effect shifted the score ${direction} the ADHD pattern at ${location}${opposite ? `, with an opposing effect at ${locationLabel(opposite)}` : ""}.`;
}

export function sliceHit(event, rect, axis, volume, position) {
  const [h, v] = PLANE_AXES[axis];
  const at = (frac, dim) => Math.max(0, Math.min(dim - 1, Math.floor(frac * dim)));
  const x = (event.clientX - rect.left) / rect.width;
  const y = (event.clientY - rect.top) / rect.height;
  return position.map((index, i) => i === h ? at(x, volume.shape[h]) : i === v ? at(1 - y, volume.shape[v]) : index);
}

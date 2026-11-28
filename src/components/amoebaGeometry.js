const TAU = Math.PI * 2;
const SAMPLES = 96;
const TEAL = [49, 91, 82];
const SAGE = [133, 170, 152];
const TERRACOTTA = [163, 84, 48];

// Scale, expansion, twist, fold, motion, error tint.
export const AMOEBA_STATES = {
  idle:       [1, 0, 0, 0, 0, 0],
  hover:      [1.04, .14, .04, .08, .03, 0],
  opening:    [1.08, .32, .13, .25, .12, 0],
  thinking:   [.82, -.36, .68, .72, .20, 0],
  responding: [1.12, .48, -.22, -.31, .30, 0],
  complete:   [1, 0, 0, 0, 0, 0],
  error:      [.96, -.10, .08, .10, 0, 1],
};

const clamp = (value, min, max) => Math.min(max, Math.max(min, value));
const mix = (from, to, fraction) => from.map((channel, index) =>
  Math.round(channel * (1 - fraction) + to[index] * fraction));

const samples = Array.from({ length: SAMPLES + 1 }, (_, index) => {
  const a = index / SAMPLES * TAU;
  const gradient = (Math.sin(a + .7) + 1) / 2;
  const accent = Math.pow(Math.max(0, Math.cos(a * 2 - 1.6)), 7) * .86;
  return {
    a, cos: Math.cos(a), sin: Math.sin(a), sin2: Math.sin(2 * a), sin3: Math.sin(3 * a),
    radius: 34 + 9 * Math.cos(3 * a + 1.1),
    depth: 13 * Math.sin(2 * a + .5),
    color: mix(mix(TEAL, SAGE, gradient * .85), TERRACOTTA, accent),
  };
});

export function renderAmoebaMesh(ctx, parameters, time, detail) {
  const [scale, expansion, twist, fold, motion, errorTint] = parameters;
  const strandCount = detail === "compact" ? 8 : 17;
  const rotation = .30 + twist * .7 + motion * .18 * Math.sin(time * .9);
  const tilt = .67 + expansion * .2;
  const spin = -.27 + twist * .4;
  const [rotCos, rotSin] = [Math.cos(rotation), Math.sin(rotation)];
  const [tiltCos, tiltSin] = [Math.cos(tilt), Math.sin(tilt)];
  const [spinCos, spinSin] = [Math.cos(spin), Math.sin(spin)];
  const sections = samples.map(sample => ({
    radius: sample.radius + expansion * 12 * sample.sin,
    tube: 10 + 3 * Math.sin(2 * sample.a + fold * 2),
    angle: sample.a * 1.5 + twist * sample.sin2,
    z: sample.depth + fold * 10 * sample.sin3,
    color: errorTint ? mix(sample.color, TERRACOTTA, errorTint * .3) : sample.color,
  }));

  const segments = [];
  for (let strand = 0; strand < strandCount; strand += 1) {
    const b = strand / strandCount * TAU;
    let previous;
    for (let index = 0; index <= SAMPLES; index += 1) {
      const sample = samples[index];
      const section = sections[index];
      const wave = motion * Math.sin(time * 2.4 + sample.a * 2 + b);
      const angle = b + section.angle + wave;
      const radius = section.radius + wave * 5 + section.tube * Math.cos(angle);
      const x = radius * sample.cos;
      const y = radius * sample.sin;
      const z = section.tube * Math.sin(angle) + section.z + wave * 6;
      const projectedX = x * rotCos - z * rotSin;
      const rotatedZ = x * rotSin + z * rotCos;
      const projectedY = y * tiltCos - rotatedZ * tiltSin;
      const depth = y * tiltSin + rotatedZ * tiltCos;
      const perspective = scale * (1 + depth * .003);
      const point = [
        75 + (projectedX * spinCos - projectedY * spinSin) * perspective,
        75 + (projectedX * spinSin + projectedY * spinCos) * perspective,
        depth,
      ];
      if (previous) segments.push({
        from: previous, to: point, depth: (previous[2] + depth) / 2, color: sections[index - 1].color,
      });
      previous = point;
    }
  }

  segments.sort((a, b) => a.depth - b.depth);
  ctx.clearRect(0, 0, 150, 150);
  ctx.lineWidth = detail === "compact" ? 1.95 : 1.22;
  ctx.lineCap = "round";
  ctx.lineJoin = "round";
  for (const { from, to, depth, color } of segments) {
    const light = .83 + Math.max(0, depth + 35) / 155;
    ctx.strokeStyle = `rgb(${color.map(channel => clamp(Math.round(channel * light), 0, 255)).join(",")})`;
    ctx.globalAlpha = .52 + clamp((depth + 50) / 100, 0, 1) * .48;
    ctx.beginPath();
    ctx.moveTo(from[0], from[1]);
    ctx.lineTo(to[0], to[1]);
    ctx.stroke();
  }
  ctx.globalAlpha = 1;
}

export function interpolateAmoebaState(current, target, elapsed) {
  const amount = 1 - Math.exp(-Math.min(elapsed, 80) / 210);
  return current.map((value, index) => {
    const next = value + (target[index] - value) * amount;
    return Math.abs(next - target[index]) < .001 ? target[index] : next;
  });
}

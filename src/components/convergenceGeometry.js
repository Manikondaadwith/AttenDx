export const FUSION_STATES = {
  ready: [1, .60, 0, 0, 0],
  preparing: [.98, 1.02, .18, .16, 0],
  fusion: [1.12, .05, .42, .31, 0],
  report: [.85, .10, -.13, .10, 0],
  complete: [.80, 0, 0, 0, 1],
};

const COLORS = ["49,91,82", "114,153,133", "163,84,48"];
// Canvas stores alpha at byte precision. Reuse the same paint strings across frames.
const PAINTS = COLORS.map(color => Array.from({ length:256 }, (_, alpha) => `rgba(${color},${alpha/255})`));
const ANGLES = [-.78, .25, 1.30];
const clamp = (value, min, max) => Math.max(min, Math.min(max, value));

// Longitudinal terms are shared by each strand in a modality.
function sectionFor(modality, u, [scale, separation, twist, motion], time) {
  const q = 2 * u - 1;
  const angle = ANGLES[modality] + twist * .20 * Math.sin(modality * 2);
  const wave = motion * Math.sin(time * 1.8 + modality * .8 + u * 4);
  const width = 24 * Math.pow(Math.max(.03, Math.sin(Math.PI * u)), .48) + 4;
  const displacement = 1.7 * q + modality * .7 + wave;
  const x = 126 * q;
  const y = (22 + twist * 8) * Math.sin(q * Math.PI * 1.25 + modality * 1.7);
  const z = 32 * Math.cos(q * Math.PI + modality * 1.8) + wave * 12;
  const cos = Math.cos(angle), sin = Math.sin(angle);
  return {
    scale, z, x: x * cos - y * sin + Math.cos(modality * Math.PI * 2 / 3 - 1.4) * separation * 62,
    y: x * sin + y * cos + Math.sin(modality * Math.PI * 2 / 3 - 1.4) * separation * 52,
    dx: -width * Math.cos(displacement) * sin, dy: width * Math.cos(displacement) * cos,
    dz: width * Math.sin(displacement),
  };
}

function project(section, v) {
  const x = section.x + section.dx * v;
  const y = section.y + section.dy * v;
  const z = section.z + section.dz * v;
  const depth = y * .45 + z * .7;
  const perspective = (1 + depth * .0025) * section.scale;
  return [260 + x * perspective, 155 + (y * .7 - z * .45) * perspective, depth];
}

export function convergencePoint(modality, u, v, parameters, time) {
  return project(sectionFor(modality, u, parameters, time), v);
}

export function renderConvergence(ctx, parameters, time, state, reduced = false, compact = false) {
  const p = reduced ? [parameters[0], parameters[1], parameters[2], 0, parameters[4]] : parameters;
  ctx.clearRect(0, 0, 520, 330);
  ctx.lineWidth = .65;
  ctx.strokeStyle = "rgba(114,153,133,.18)";
  for (let i = 0; i < 3; i++) {
    ctx.beginPath();
    ctx.ellipse(260,155,172+i*14,103+i*7,-.08,0,Math.PI*2);
    ctx.stroke();
  }
  ctx.save();
  ctx.translate(260,265);
  ctx.scale(1,.18);
  const shadow = ctx.createRadialGradient(0,0,3,0,0,135);
  shadow.addColorStop(0,"rgba(49,91,82,.12)");
  shadow.addColorStop(1,"rgba(49,91,82,0)");
  ctx.fillStyle = shadow;
  ctx.fillRect(-150,-150,300,300);
  ctx.restore();

  const N = compact ? 48 : 68, M = compact ? 9 : 14;
  const faces = [], lines = [];
  for (let modality = 0; modality < 3; modality++) {
    const sections = Array.from({ length:N+1 }, (_, k) => sectionFor(modality,k/N,p,time));
    const grid = Array.from({ length:M+1 }, (_,j) => sections.map(item => project(item,j/M*2-1)));
    for (let k = 0; k < N; k++) {
      const points = [grid[0][k],grid[0][k+1],grid[M][k+1],grid[M][k]];
      faces.push({ points, modality, depth:points.reduce((sum,point) => sum+point[2],0)/4 });
    }
    for (let j = 0; j <= M; j++) {
      for (let k = 0; k < N; k++) {
        const a = grid[j][k], b = grid[j][k+1];
        lines.push({ a,b,modality,index:k,depth:(a[2]+b[2])/2, edge:j===0 || j===M });
      }
    }
    for (let k = 0; k <= N; k+=4) {
      for (let j = 0; j < M; j++) {
        const a = grid[j][k], b = grid[j+1][k];
        lines.push({ a,b,modality,index:k,depth:(a[2]+b[2])/2,cross:true });
      }
    }
  }
  faces.sort((a,b) => a.depth-b.depth);
  for (const face of faces) {
    const alpha = clamp(.05 + Math.max(0,face.depth+40)*.001,.05,.22);
    ctx.fillStyle = PAINTS[face.modality][Math.round(alpha*255)];
    ctx.beginPath();
    ctx.moveTo(face.points[0][0],face.points[0][1]);
    for (let i = 1; i < 4; i++) ctx.lineTo(face.points[i][0],face.points[i][1]);
    ctx.closePath();
    ctx.fill();
  }
  lines.sort((a,b)=>a.depth-b.depth);
  ctx.lineCap = "round";
  for (const line of lines) {
    const highlight = state === "fusion" && !reduced &&
      Math.abs(line.index/N - (time*.24+line.modality*.33)%1) < .045;
    const alpha = highlight ? 1 : line.cross ? .18 : clamp(.40+(line.depth+45)*.004,.15,.90);
    ctx.strokeStyle = PAINTS[line.modality][Math.round(alpha*255)];
    ctx.lineWidth = highlight ? 1.7 : line.edge ? 1.2 : line.cross ? .45 : .70;
    ctx.beginPath();
    ctx.moveTo(line.a[0],line.a[1]);
    ctx.lineTo(line.b[0],line.b[1]);
    ctx.stroke();
  }
  if (p[4] <= .001) return;
  ctx.save();
  ctx.globalAlpha = clamp(p[4],0,1);
  ctx.fillStyle = "#FFFFFF";
  ctx.strokeStyle = "#85AA98";
  ctx.lineWidth = 1.2;
  ctx.beginPath();
  if (ctx.roundRect) ctx.roundRect(234,118,52,72,7);
  else {
    ctx.moveTo(241,118); ctx.arcTo(286,118,286,190,7);
    ctx.arcTo(286,190,234,190,7); ctx.arcTo(234,190,234,118,7);
    ctx.arcTo(234,118,286,118,7); ctx.closePath();
  }
  ctx.fill();
  ctx.stroke();
  ctx.strokeStyle = "#729985";
  ctx.lineWidth = 1.5;
  ctx.beginPath();
  ctx.moveTo(244,133);ctx.lineTo(276,133);
  ctx.moveTo(244,143);ctx.lineTo(270,143);
  ctx.stroke();
  ctx.strokeStyle = "#315B52";
  ctx.lineWidth = 2;
  ctx.beginPath();
  ctx.moveTo(249,168);ctx.lineTo(257,176);ctx.lineTo(272,159);
  ctx.stroke();
  ctx.restore();
}

export function interpolateFusion(current, target, elapsed) {
  const amount = 1 - Math.exp(-Math.min(elapsed,80)/450);
  return current.map((value,index) => {
    const next = value + (target[index]-value)*amount;
    return Math.abs(next-target[index]) < .001 ? target[index] : next;
  });
}

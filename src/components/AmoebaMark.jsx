import { memo, useLayoutEffect, useRef } from "react";
import { AMOEBA_STATES, interpolateAmoebaState, renderAmoebaMesh } from "./amoebaGeometry.js";
import "./amoeba-mark.css";

const reducedMotion = "(prefers-reduced-motion: reduce)";

const AmoebaMark = memo(function AmoebaMark({
  size = 68, detail = size < 96 ? "compact" : "full", state = "idle", label,
}) {
  const canvasRef = useRef(null);
  const setState = useRef(null);

  useLayoutEffect(() => {
    const canvas = canvasRef.current;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    const preference = window.matchMedia(reducedMotion);
    let visualState = canvas.dataset.state;
    let current = [...AMOEBA_STATES.idle];
    let target = AMOEBA_STATES.idle;
    let visible = true;
    let measurable = false;
    let frame = null;
    let lastFrame = 0;
    let lastPaint = -Infinity;

    function pause() {
      if (frame !== null) cancelAnimationFrame(frame);
      frame = null;
      lastFrame = 0;
    }
    function schedule() {
      if (frame === null && visible && measurable && !document.hidden) frame = requestAnimationFrame(tick);
    }
    function tick(now) {
      frame = null;
      current = preference.matches ? target : interpolateAmoebaState(current, target, lastFrame ? now - lastFrame : 16);
      lastFrame = now;
      const settled = current.every((value, index) => value === target[index]);
      const moving = target[4] > 0;
      const paintInterval = now - lastPaint;
      if (paintInterval >= 40 || (settled && !moving)) {
        renderAmoebaMesh(ctx, current, now / 1000, detail);
        lastPaint = paintInterval < 80 ? now - paintInterval % 40 : now;
      }
      if (!settled || moving) schedule();
      else lastFrame = 0;
    }
    function updateTarget(next = visualState) {
      visualState = next;
      target = [...AMOEBA_STATES[next]];
      if (preference.matches) target[4] = 0;
      schedule();
    }
    function resize() {
      const { width, height } = canvas.getBoundingClientRect();
      measurable = width > 0 && height > 0;
      if (!measurable) { pause(); return; }
      const ratio = Math.min(window.devicePixelRatio || 1, 2);
      const pixelWidth = Math.round(width * ratio);
      const pixelHeight = Math.round(height * ratio);
      if (canvas.width === pixelWidth && canvas.height === pixelHeight) return;
      canvas.width = pixelWidth;
      canvas.height = pixelHeight;
      const scale = Math.min(pixelWidth, pixelHeight) / 150;
      ctx.setTransform(scale, 0, 0, scale, (pixelWidth - 150 * scale) / 2, (pixelHeight - 150 * scale) / 2);
      if (visible && !document.hidden) {
        if (preference.matches) current = target;
        renderAmoebaMesh(ctx, current, performance.now() / 1000, detail);
        schedule();
      }
    }
    function onVisibility() {
      if (document.hidden || !visible) pause();
      else schedule();
    }
    const resizeObserver = new ResizeObserver(resize);
    const intersectionObserver = new IntersectionObserver(([entry]) => {
      visible = entry.isIntersecting;
      onVisibility();
    });
    const onMotion = () => updateTarget();
    setState.current = updateTarget;
    updateTarget();
    resize();
    resizeObserver.observe(canvas);
    intersectionObserver.observe(canvas);
    window.addEventListener("resize", resize);
    document.addEventListener("visibilitychange", onVisibility);
    preference.addEventListener("change", onMotion);
    return () => {
      setState.current = null;
      pause();
      resizeObserver.disconnect();
      intersectionObserver.disconnect();
      window.removeEventListener("resize", resize);
      document.removeEventListener("visibilitychange", onVisibility);
      preference.removeEventListener("change", onMotion);
    };
  }, [detail]);

  useLayoutEffect(() => { setState.current?.(state); }, [state]);

  return <canvas ref={canvasRef} className="ad-amoeba-mark" data-state={state}
    aria-hidden={label ? undefined : true} role={label ? "img" : undefined} aria-label={label}
    style={{ "--amoeba-mark-size": `${size}px` }}/>;
});

export default AmoebaMark;

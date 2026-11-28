import { useLayoutEffect, useRef } from "react";
import { FUSION_STATES, interpolateFusion, renderConvergence } from "./convergenceGeometry.js";

export default function ConvergenceSculpture({ state = "ready" }) {
  const canvasRef = useRef(null);
  const currentRef = useRef([...FUSION_STATES[state]]);
  const changeState = useRef(null);

  useLayoutEffect(() => {
    const canvas = canvasRef.current;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)");
    let mode = canvas.dataset.state;
    let target = FUSION_STATES[mode];
    let frame = null, lastTick = 0, lastPaint = -Infinity;
    let visible = true, measured = false, compact = false;
    function pause() {
      if (frame !== null) cancelAnimationFrame(frame);
      frame = null;
      lastTick = 0;
    }
    function schedule() {
      if (frame === null && visible && measured && !document.hidden) frame = requestAnimationFrame(tick);
    }
    function tick(now) {
      frame = null;
      currentRef.current = reduced.matches ? target : interpolateFusion(currentRef.current,target,lastTick ? now-lastTick : 16);
      lastTick = now;
      const settled = currentRef.current.every((value,i)=>value===target[i]);
      const moving = target[3] > 0 && !reduced.matches;
      const interval = now-lastPaint;
      if (interval >= 36 || (settled && !moving)) {
        renderConvergence(ctx,currentRef.current,now/1000,mode,reduced.matches,compact);
        lastPaint = interval < 72 ? now - interval % 36 : now;
      }
      if (!settled || moving) schedule();
      else lastTick = 0;
    }
    function resize() {
      const {width,height} = canvas.getBoundingClientRect();
      measured = width > 0 && height > 0;
      if (!measured) { pause(); return; }
      const ratio = Math.min(window.devicePixelRatio || 1,2);
      const w = Math.round(width*ratio), h = Math.round(height*ratio);
      const wasCompact = compact;
      compact = width <= 390;
      if (canvas.width === w && canvas.height === h && compact === wasCompact) return;
      canvas.width = w;
      canvas.height = h;
      ctx.setTransform(w/520,0,0,h/330,0,0);
      schedule();
    }
    function visibility() {
      if (!visible || document.hidden) pause();
      else schedule();
    }
    const resizeObserver = new ResizeObserver(resize);
    const intersection = new IntersectionObserver(([entry]) => {visible=entry.isIntersecting;visibility();});
    const motionChange = () => schedule();
    changeState.current = next => {mode=next;target=FUSION_STATES[next];schedule();};
    resize();
    schedule();
    resizeObserver.observe(canvas);
    intersection.observe(canvas);
    reduced.addEventListener("change",motionChange);
    document.addEventListener("visibilitychange",visibility);
    window.addEventListener("resize",resize);
    return () => {
      pause();
      changeState.current=null;
      resizeObserver.disconnect();
      intersection.disconnect();
      reduced.removeEventListener("change",motionChange);
      document.removeEventListener("visibilitychange",visibility);
      window.removeEventListener("resize",resize);
    };
  }, []);

  useLayoutEffect(() => {changeState.current?.(state);},[state]);

  return <canvas className="amfn-sculpture" ref={canvasRef} data-state={state} width={520} height={330} aria-hidden="true"/>;
}

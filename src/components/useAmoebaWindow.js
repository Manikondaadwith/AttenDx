import { useLayoutEffect, useRef, useState } from "react";
import {
  AMOEBA_SIZES, amoebaDragBox, amoebaLauncher, amoebaViewport, amoebaWindowBox, fitAmoebaBox, isAmoebaCompact,
  nearestAmoebaSize, readAmoebaWindow, saveAmoebaWindow,
} from "../services/amoebaWindow.js";

const arrowDirections = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] };

export function useAmoebaWindow(sessionKey, visible) {
  const [preferences, setPreferences] = useState(() => readAmoebaWindow(sessionKey));
  const [viewport, setViewport] = useState(amoebaViewport);
  const [preview, setPreview] = useState(null);
  const scroll = useRef({ scrollTop: preferences.scrollTop, following: preferences.following });
  const interaction = useRef(null);
  const frame = useRef(null);
  const scrollFrame = useRef(null);
  const compact = isAmoebaCompact(viewport);
  const box = preview ? fitAmoebaBox(viewport, preview) : amoebaWindowBox(viewport, preferences.size, preferences.position);
  const persist = () => saveAmoebaWindow(sessionKey, { ...preferences, ...scroll.current });

  useLayoutEffect(() => {
    function update() { setViewport(amoebaViewport()); }
    const visual = window.visualViewport;
    window.addEventListener("resize", update);
    visual?.addEventListener("resize", update);
    visual?.addEventListener("scroll", update);
    update();
    return () => {
      window.removeEventListener("resize", update);
      visual?.removeEventListener("resize", update);
      visual?.removeEventListener("scroll", update);
      cancelAnimationFrame(frame.current);
    };
  }, []);

  useLayoutEffect(() => {
    persist();
    window.addEventListener("pagehide", persist);
    return () => {
      window.removeEventListener("pagehide", persist);
      cancelAnimationFrame(scrollFrame.current);
      scrollFrame.current = null;
    };
  }, [preferences, sessionKey]);

  useLayoutEffect(() => {
    if (visible && !compact) return;
    const current = interaction.current;
    if (!current) return;
    interaction.current = null;
    cancelAnimationFrame(frame.current);
    frame.current = null;
    if (current.target.hasPointerCapture(current.id)) current.target.releasePointerCapture(current.id);
    setPreview(null);
  }, [visible, compact]);

  function saveScroll(scrollTop, following) {
    scroll.current = { scrollTop, following };
    if (scrollFrame.current === null) {
      scrollFrame.current = requestAnimationFrame(() => {
        scrollFrame.current = null;
        persist();
      });
    }
  }

  function begin(event, resize = false) {
    if (compact || interaction.current || !event.isPrimary || event.button !== 0) return;
    if (!resize && event.target.closest("button")) return;
    event.preventDefault();
    const target = event.currentTarget;
    target.focus({ preventScroll: true });
    target.setPointerCapture(event.pointerId);
    interaction.current = { id: event.pointerId, target, box, startX: event.clientX, startY: event.clientY, resize, latest: box };
    setPreview(box);
  }

  function move(event) {
    const current = interaction.current;
    if (current?.id !== event.pointerId) return;
    current.latest = amoebaDragBox(viewport, current.box, event.clientX - current.startX, event.clientY - current.startY, current.resize);
    if (frame.current === null) frame.current = requestAnimationFrame(() => {
      frame.current = null;
      if (interaction.current) setPreview(interaction.current.latest);
    });
  }

  function commit(box, size = preferences.size) {
    setPreferences(current => ({ ...current, size, position: { x: box.x, y: box.y } }));
  }

  function snap(box, size) {
    const preferred = AMOEBA_SIZES[size];
    return fitAmoebaBox(viewport, { ...preferred, x: box.x + box.width - preferred.width, y: box.y });
  }

  function end(event) {
    const current = interaction.current;
    if (current?.id !== event.pointerId) return;
    interaction.current = null;
    cancelAnimationFrame(frame.current);
    frame.current = null;
    setPreview(null);
    if (event.type !== "pointerup") return;
    if (current.resize) {
      const size = nearestAmoebaSize(viewport, current.latest, preferences.size);
      commit(snap(current.latest, size), size);
    } else commit(current.latest);
  }

  function moveWithKeys(event) {
    if (compact || event.target !== event.currentTarget || !arrowDirections[event.key]) return;
    event.preventDefault();
    const [x, y] = arrowDirections[event.key];
    const step = event.shiftKey ? 48 : 16;
    commit(amoebaDragBox(viewport, box, x * step, y * step, false));
  }

  function resizeWithKeys(event) {
    const direction = arrowDirections[event.key];
    if (!direction) return;
    event.preventDefault();
    const size = Math.max(0, Math.min(AMOEBA_SIZES.length - 1, preferences.size + direction[0] + direction[1]));
    if (size !== preferences.size) commit(snap(box, size), size);
  }

  const pointerHandlers = { onPointerMove: move, onPointerUp: end, onPointerCancel: end, onLostPointerCapture: end };
  return {
    box, compact, launcherBox: amoebaLauncher(viewport), interacting: Boolean(preview), scroll, saveScroll,
    privacySeen: preferences.privacySeen,
    dismissPrivacy: () => setPreferences(current => ({ ...current, privacySeen: true })),
    drag: { ...pointerHandlers, onPointerDown: event => begin(event), onKeyDown: moveWithKeys },
    resize: { ...pointerHandlers, onPointerDown: event => begin(event, true), onKeyDown: resizeWithKeys },
  };
}

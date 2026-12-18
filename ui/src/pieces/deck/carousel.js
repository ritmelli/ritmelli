const motion = matchMedia("(prefers-reduced-motion: reduce)");
const slide = { duration: 1450, easing: "cubic-bezier(.32,.08,.21,1)" };

/**
 * Resize the moving window onto the samples with the covers. Scaling the final canvas would cut off
 * the left part of the old waveform at the first frame of the slide.
 * @param {HTMLElement} stage
 * @param {DOMRect} from
 */
export function settleWave(stage, from) {
  if (motion.matches || document.hidden) return;
  const to = stage.getBoundingClientRect();
  if (!to.width) return;
  stage.animate([
    { translate: `${from.left - to.left}px ${from.top - to.top}px`, width: `${from.width}px`, height: `${from.height}px` },
    { translate: "0 0", width: `${to.width}px`, height: `${to.height}px` },
  ], slide);
}

/**
 * Measure the visible cover and its two lines just before the layout changes. Move their counterparts
 * from those same positions once the new layout is in place. Keep the old left side only for its exit.
 * @param {HTMLElement} root
 * @param {HTMLElement} pair
 * @param {string[]} single
 * @param {string[]} left
 * @param {string[]} right
 */
export function carousel(root, pair, single, left, right) {
  /** @param {string[]} selectors */
  const parts = (selectors) => selectors.map((s) => /** @type {HTMLElement} */ (root.querySelector(s)));
  let current = "", incoming = "";
  /** @type {Animation[]} */
  const running = [];
  /**
   * @param {string} track
   * @param {string} from
   * @param {string} next
   */
  return (track, from, next) => {
    if (incoming === next && current === track) return;
    const entering = Boolean(next);
    const change = entering ? !incoming && Boolean(from) && current === from : incoming === track;
    const handover = entering && incoming === next && track === next;
    [current, incoming] = [track, next];
    if (handover) return;
    const before = track && change && !motion.matches && !document.hidden
      ? parts(entering ? single : right).map((part) => part.getBoundingClientRect()) : null;
    for (const animation of running.splice(0)) animation.cancel();
    root.removeAttribute("data-departing");
    if (!before?.[0].width) return;
    return () => {
      const targets = parts(entering ? left : single);
      const after = targets.map((part) => part.getBoundingClientRect());
      if (!after[0].width) return;
      const offset = pair.offsetWidth / 2;
      targets.forEach((part, i) => {
        const a = before[i], b = after[i];
        if (!a.height || !b.height) return;
        const start = `translate(${a.x - b.x}px, ${a.y - b.y}px) scale(${a.height / b.height})`;
        running.push(part.animate([
          { transformOrigin: "0 0", transform: start },
          { transformOrigin: "0 0", transform: "none" },
        ], slide));
      });
      if (entering) {
        const start = { transform: `translateX(${offset}px)`, opacity: 0 };
        for (const part of parts(right)) running.push(part.animate([start, { transform: "none", opacity: 1 }], slide));
      } else {
        root.setAttribute("data-departing", "");
        const end = { transform: "translateX(max(-225px, -50%))", opacity: 0 };
        const exit = pair.animate([{ transform: "none", opacity: 1 }, end], { ...slide, duration: 1050 });
        exit.onfinish = () => root.removeAttribute("data-departing");
        running.push(exit);
      }
    };
  };
}

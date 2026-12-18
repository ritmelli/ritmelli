const motion = matchMedia("(prefers-reduced-motion: reduce)");
const slide = { duration: 1450, easing: "cubic-bezier(.32,.08,.21,1)" };

/**
 * Resize the moving window onto the samples with the covers. Scaling the final canvas would cut off
 * the left part of the old waveform at the first frame of the slide.
 * @param {HTMLElement} player
 * @param {number} bottom
 * @param {HTMLElement} stage
 * @param {DOMRect} from
 */
export function settleWave(player, bottom, stage, from) {
  if (motion.matches || document.hidden) return;
  const to = stage.getBoundingClientRect();
  if (!to.width) return;
  const moving = stage.animate([
    { translate: `${from.left - to.left}px ${from.top - to.top}px`, width: `${from.width}px`, height: `${from.height}px` },
    { translate: "0 0", width: `${to.width}px`, height: `${to.height}px` },
  ], slide);
  // On compact screens the shelf tabs would snap up through the returning wave.
  const gap = bottom - player.getBoundingClientRect().bottom;
  if (gap > 0) {
    const room = player.animate([{ marginBottom: `${gap}px` }, { marginBottom: "0px" }], slide);
    moving.oncancel = () => room.cancel();
  }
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
    // With a long overlap the incoming track is already on the single cover when the pair appears.
    const onRight = current === next && current !== from;
    const change = entering ? !incoming && Boolean(from) && (current === from || onRight) : incoming === track;
    const handover = entering && incoming === next && track === next;
    [current, incoming] = [track, next];
    if (handover) return;
    const before = track && change && !motion.matches && !document.hidden
      ? parts(entering ? single : right).map((part) => part.getBoundingClientRect()) : null;
    for (const animation of running.splice(0)) animation.cancel();
    root.removeAttribute("data-departing");
    if (!before?.[0].width) return;
    const origin = pair.getBoundingClientRect();
    return () => {
      const targets = parts(entering ? (onRight ? right : left) : single);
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
        const start = { transform: `translateX(${onRight ? -offset : offset}px)`, opacity: 0 };
        for (const part of parts(onRight ? left : right)) running.push(part.animate([start, { transform: "none", opacity: 1 }], slide));
      } else {
        root.setAttribute("data-departing", "");
        const box = pair.getBoundingClientRect();
        const start = { transform: `translate(${origin.left - box.left}px, ${origin.top - box.top}px)`, opacity: 1 };
        const end = { transform: "translateX(max(-225px, -50%))", opacity: 0 };
        const exit = pair.animate([start, end], { ...slide, duration: 1050 });
        exit.onfinish = () => root.removeAttribute("data-departing");
        running.push(exit);
      }
    };
  };
}

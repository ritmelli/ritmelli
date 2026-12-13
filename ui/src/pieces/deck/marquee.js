const MARQUEE_PX_S = 36;
const MARQUEE_PAUSE_S = 2;

const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)");

/**
 * Runs `line`, inside `heading`, as a marquee, and gives the function that writes a text in it. A text wider than the
 * heading, on a page that does not ask for reduced motion, takes a copy after it that screen readers skip, and the line
 * holds still for MARQUEE_PAUSE_S, then slides left by one copy at MARQUEE_PX_S, again and again. The last text is
 * measured again when the heading changes size, when the fonts load and when the motion setting changes.
 * @param {HTMLElement} heading
 * @param {HTMLElement} line
 */
export function marquee(heading, line) {
  let text = "";

  function measure() {
    for (const running of line.getAnimations()) running.cancel();
    const first = Object.assign(document.createElement("span"), { textContent: text });
    line.replaceChildren(first);
    if (reducedMotion.matches || heading.scrollWidth <= heading.clientWidth + 1) return;
    const copy = /** @type {HTMLElement} */ (first.cloneNode(true));
    copy.setAttribute("aria-hidden", "true");
    line.append(copy);
    const step = copy.offsetLeft - first.offsetLeft;
    const total = step / MARQUEE_PX_S + MARQUEE_PAUSE_S;
    const start = { transform: "translateX(0)" };
    const frames = [start, { ...start, offset: MARQUEE_PAUSE_S / total }, { transform: `translateX(${-step}px)` }];
    line.animate(frames, { duration: total * 1000, iterations: Infinity });
  }

  new ResizeObserver(() => requestAnimationFrame(measure)).observe(heading);
  reducedMotion.addEventListener("change", measure);
  document.fonts.ready.then(measure);
  /** @param {string} written */
  return (written) => {
    text = written;
    measure();
  };
}

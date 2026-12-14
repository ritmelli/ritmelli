const LOAD = performance.timeOrigin;
/** @type {Array<{key: string, close: () => void}>} */
const stack = [];
/** @type {() => boolean} */
let held = () => false;

history.replaceState({ load: LOAD }, "");
addEventListener("popstate", (event) => {
  const foreign = Boolean(event.state && event.state.load !== LOAD);
  const depth = foreign ? 0 : (event.state?.depth ?? 0);
  if (depth > stack.length) {
    history.back();
    return;
  }
  if (held()) {
    if (foreign || depth < stack.length) history.forward();
    return;
  }
  for (const layer of stack.splice(depth).reverse()) layer.close();
  if (foreign) history.back();
});

/**
 * Holds a history entry while an overlay stays open, so the browser or Android back button closes it before leaving
 * the page, as v0.7.0 did for search results under 900 px and the phone stage.
 * @param {string} key
 * @param {() => void} close
 */
export function pushBack(key, close) {
  if (stack.some((each) => each.key === key)) return;
  stack.push({ key, close });
  history.pushState({ load: LOAD, depth: stack.length }, "");
}

/** @param {string} key */
export function popBack(key) {
  if (stack.at(-1)?.key !== key) return;
  stack.pop();
  history.back();
}

/**
 * While `hold` gives true, a back navigation closes no overlay: the history goes forward again to the entry of the top
 * one. The off card holds it, since nothing under the card may close before the app comes back.
 * @param {() => boolean} hold
 */
export function holdBack(hold) {
  held = hold;
}

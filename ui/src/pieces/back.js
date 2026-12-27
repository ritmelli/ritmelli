const LOAD = performance.timeOrigin;
/** @type {Array<{key: string, close: () => void}>} */
const stack = [];
/** The entries of overlays under the page: the depth of the entry it is on. */
let entries = 0;
let going = false;
/** @type {() => boolean} */
let held = () => false;

/**
 * Gives the history one entry per open overlay, in one step back or in new entries. While a step back is on its way it
 * waits: a new entry would be lost as that step lands, and the next step back would leave the page.
 */
function settle() {
  if (going) return;
  if (entries > stack.length) {
    going = true;
    history.go(stack.length - entries);
  }
  while (entries < stack.length) {
    entries += 1;
    history.pushState({ load: LOAD, depth: entries }, "");
  }
}

history.replaceState({ load: LOAD }, "");
addEventListener("popstate", (event) => {
  const foreign = Boolean(event.state && event.state.load !== LOAD);
  const depth = foreign ? 0 : (event.state?.depth ?? 0);
  entries = depth;
  if (going) {
    going = false;
    settle();
    return;
  }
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
  settle();
}

/**
 * Takes back the entry of an overlay that closed by itself, also under another one. The entries taken before the step
 * back runs leave history in that one step, and an overlay that opens before it runs takes one of them over.
 * @param {string} key
 */
export function popBack(key) {
  const at = stack.findIndex((each) => each.key === key);
  if (at < 0) return;
  stack.splice(at, 1);
  queueMicrotask(settle);
}

/**
 * While `hold` gives true, a back navigation closes no overlay: the history goes forward again to the entry of the top
 * one. The off card holds it, since nothing under the card may close before the app comes back.
 * @param {() => boolean} hold
 */
export function holdBack(hold) {
  held = hold;
}

/**
 * Whether element shows on the page: it has a box, and no visibility hides it. The option of checkVisibility for the
 * visibility is checkVisibilityCSS, the name every browser with checkVisibility knows, since Chrome 105, Firefox 106
 * and Safari 17.4; Chrome before 121 and Firefox before 122 ignore its newer name, visibilityProperty. A browser with
 * no checkVisibility, as Safari before 17.4 on an older iPhone, tells it by the boxes of element and its visibility.
 * @param {Element} element
 */
export function seen(element) {
  return element.checkVisibility?.({ checkVisibilityCSS: true }) ??
    (element.getClientRects().length > 0 && getComputedStyle(element).visibility === "visible");
}

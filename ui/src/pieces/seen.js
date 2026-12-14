/**
 * Whether element shows on the page: it has a box, and no visibility hides it. Before Chrome 121 and Firefox 122 the
 * option of checkVisibility for the visibility is named only checkVisibilityCSS, and a browser ignores a name it does
 * not know, so both names go. A browser with no checkVisibility, as Safari before 17.4 on an older iPhone, tells it by
 * the boxes of element and its visibility.
 * @param {Element} element
 */
export function seen(element) {
  return element.checkVisibility?.({ visibilityProperty: true, checkVisibilityCSS: true }) ??
    (element.getClientRects().length > 0 && getComputedStyle(element).visibility === "visible");
}

/**
 * Whether element shows on the page: it has a box, and no visibility hides it. A browser with no checkVisibility, as
 * Safari before 17.4 on an older iPhone, tells it by the boxes of element and its visibility.
 * @param {Element} element
 */
export function seen(element) {
  return element.checkVisibility?.({ visibilityProperty: true }) ??
    (element.getClientRects().length > 0 && getComputedStyle(element).visibility === "visible");
}

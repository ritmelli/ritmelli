const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)");

/**
 * How a scroll that a piece starts moves: smoothly, or at once when the person asks for reduced motion.
 * @returns {ScrollBehavior}
 */
export function scrollBehavior() {
  return reducedMotion.matches ? "auto" : "smooth";
}

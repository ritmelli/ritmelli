/**
 * The sheen of a glass control: a soft light that follows the mouse over it. Each move of the mouse writes where it is
 * inside the nearest .sheen under it, as --mx and --my, and glass.css lights that point while the mouse hovers. A piece
 * whose control takes the class imports this module once.
 */
document.addEventListener("pointermove", (event) => {
  const control = event.target instanceof Element ? event.target.closest(".sheen") : null;
  if (!(control instanceof HTMLElement)) return;
  const { left, top } = control.getBoundingClientRect();
  control.style.setProperty("--mx", `${event.clientX - left}px`);
  control.style.setProperty("--my", `${event.clientY - top}px`);
});

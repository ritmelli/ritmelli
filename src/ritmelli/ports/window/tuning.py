from ritmelli.kernel import Constant

AUTOHIDE_GAP = Constant(
    2,
    "px",
    why="Maximized on a display whose taskbar hides itself, the page stops this far "
    "from the taskbar's edge, so the mouse at that edge reaches the taskbar and it "
    "shows.",
)

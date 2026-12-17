from ritmelli.kernel import Constant

AUTOHIDE_GAP = Constant(
    2,
    "px",
    why="Maximized on a screen whose taskbar hides itself, the page stops this far "
    "from the taskbar's edge, so the mouse at that edge reaches the taskbar and it "
    "shows.",
)

RESTORE_GAP = Constant(
    24,
    "px",
    why="Leave room on each side of the restored window so its edges stand out "
    "against the desktop and stay clear of the taskbar.",
)

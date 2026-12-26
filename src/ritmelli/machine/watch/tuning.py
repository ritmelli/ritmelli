from ritmelli.kernel import Constant

TURN_S = Constant(1.0, "s", why="The shortest stall told lasts a few turns.")
SOUND_S = Constant(3.0, "s", why="The filter gives the raw voice back sooner.")
LONG_TURN_S = Constant(3.0, "s", why="A turn that nothing holds takes about TURN_S.")
WORKED = Constant(
    0.1, "of the turn", why="A suspended app takes no processor, and waking takes some."
)
QUIET_S = Constant(60.0, "s", why="A part that comes and goes would fill the journal.")
LAST_TURN_S = Constant(1.0, "s", why="A turn that hangs must not hold the app open.")

from ritmelli.kernel import Constant

TURN_S = Constant(1.0, "s", why="The shortest stall told lasts a few turns.")
SOUND_S = Constant(3.0, "s", why="The filter gives the raw voice back sooner.")
CONNECTION_S = Constant(5.0, "s", why="No answer of the app holds the connection.")
WINDOW_S = Constant(5.0, "s", why="Windows itself waits before it says so.")
LONG_TURN_S = Constant(3.0, "s", why="A turn that nothing holds takes about TURN_S.")
TORN_S = Constant(1.0, "s", why="A turn held for less than this is no long one yet.")
WORKED = Constant(
    0.1, "of the turn", why="A suspended app takes no processor, and waking takes some."
)
QUIET_S = Constant(60.0, "s", why="A part that comes and goes would fill the journal.")
LAST_TURN_S = Constant(1.0, "s", why="A turn that hangs must not hold the app open.")
BOX_S = Constant(5.0, "s", why="An apply and a reaction only compute.")
RAIL_S = Constant(30.0, "s", why="A slow driver takes long to open a device.")
SOURCES_S = Constant(
    60.0, "s", why="A track can wait for its download and then for its stream."
)

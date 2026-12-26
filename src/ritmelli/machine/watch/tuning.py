from ritmelli.kernel import Constant

TURN_S = Constant(1.0, "s", why="The shortest stall told lasts a few turns.")
SOUND_S = Constant(3.0, "s", why="The filter gives the raw voice back within 1 s.")
LONG_TURN_S = Constant(3.0, "s", why="A turn that nothing holds takes about 1 s.")
LAST_TURN_S = Constant(1.0, "s", why="A turn that hangs must not hold the app open.")

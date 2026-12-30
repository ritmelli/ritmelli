from ritmelli.features.transition.tuning import QUIET_AFTER
from ritmelli.ports.clock.effects import Wait


def quiet() -> Wait:
    return Wait(QUIET_AFTER, lane="transition.quiet")

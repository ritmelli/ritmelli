from ritmelli.features.transition.tuning import TRY_AGAIN_AFTER
from ritmelli.ports.clock.effects import Wait


def try_again(qid: str | None, /) -> Wait:
    return Wait(TRY_AGAIN_AFTER, lane=f"transition.again:{qid}")

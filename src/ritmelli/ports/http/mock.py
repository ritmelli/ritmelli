from ritmelli.kernel import Emit, runs
from ritmelli.ports.http.effects import Get, Got


@runs(Get, rail="general")
def get(effect: Get, emit: Emit, /) -> None:
    emit(Got(effect, 204))

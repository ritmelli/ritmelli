from ritmelli.kernel import Emit, runs
from ritmelli.ports.http.effects import Get, Got, Post, Posted


@runs(Post, rail="general")
def post(effect: Post, emit: Emit, /) -> None:
    emit(Posted(effect, 204))


@runs(Get, rail="general")
def get(effect: Get, emit: Emit, /) -> None:
    emit(Got(effect, 204))

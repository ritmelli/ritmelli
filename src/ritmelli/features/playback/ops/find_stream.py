from ritmelli.sources.effects import Resolve
from ritmelli.storage.effects import FindAudio


def find_stream(
    ref: str, lane: str, /, *, similar: bool = False, on_air: str | None = None
) -> Resolve | FindAudio:
    record = ref.removeprefix("shelf:")
    if record != ref:
        return FindAudio(record, lane=lane)
    return Resolve(ref, lane=lane, similar=similar, on_air=on_air)

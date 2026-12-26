from dataclasses import replace

from ritmelli.features.library.state import Record
from ritmelli.features.queue.ops.retire import VIDEO_KEY
from ritmelli.features.queue.ops.video_id import video_id
from ritmelli.features.queue.state import QueueState
from ritmelli.kernel import State


def from_youtube(asked: str, /) -> bool:
    return VIDEO_KEY.fullmatch(asked) is not None


def pasted_from_youtube(given: str, /) -> bool:
    return video_id(given) not in (None, given)


def downloaded_from_youtube(state: State, asked: str, record: Record, /) -> State:
    if not record.from_youtube or asked != f"youtube:{record.id}":
        return state
    queue = state[QueueState]
    items = tuple(
        replace(
            each,
            title=record.title,
            channel=record.channel,
            thumb=record.thumb,
            from_youtube=True,
        )
        if each.ref == asked and not each.from_youtube
        else each
        for each in queue.items
    )
    return state.put(replace(queue, items=items))

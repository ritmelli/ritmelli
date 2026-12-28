from dataclasses import replace

from ritmelli.audio.effects import LoadDeck, PrepareTransition
from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.library.ops.lufs_of import lufs_of
from ritmelli.features.library.ops.ref_by_id import ref_by_id
from ritmelli.features.library.state import LibraryState
from ritmelli.features.playback.ops.filled import filled
from ritmelli.features.playback.ops.waveform_key import keep_waveform
from ritmelli.features.queue.ops.as_stream import recording
from ritmelli.features.queue.ops.wants_channel import wants_channel
from ritmelli.features.queue.state import ChannelWanted, QueueState
from ritmelli.features.transition.ops.given_up import given_up
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import Outcome, Result, State
from ritmelli.ports.analysis.effects import StopAnalysis
from ritmelli.sources.effects import Resolved
from ritmelli.storage.effects import AudioFound


def prepare(state: State, ref: str, found: Resolved | AudioFound, /) -> Outcome[Result]:
    transition, items = state[TransitionState], state[QueueState].items
    if transition.stage != "finding":
        return Outcome(state)
    if not items or items[0].qid != transition.qid:
        return Outcome(state.put(replace(transition, stage="due", qid=None)))
    if items[0].ref != ref:
        match found:
            case Resolved() if items[0].job == ref:
                if not recording(state, items[0].ref, found):
                    return given_up(state, "finding")
            case _:
                return Outcome(state)
    video = ref_by_id(state, found)
    lufs = lufs_of(state, ref, video)
    load = LoadDeck(
        found.stream, 0.0, False, lufs, video, keep_waveform=keep_waveform(found)
    )
    planning = replace(transition, stage="planning")
    queue = state[QueueState]
    head = filled(queue.items[0], found)
    kept = replace(queue, items=(head, *queue.items[1:]))
    wanted = (ChannelWanted(),) if wants_channel(head) else ()
    preparing = PrepareTransition(load, lane="transition.plan")
    busy = (
        state[LibraryState].analyzing is not None
        or state[AutoplayState].analyzing is not None
    )
    stop = (StopAnalysis(),) if busy else ()
    told = state.put(planning).put(kept)
    return Outcome(told, effects=(*stop, preparing), events=wanted)

from dataclasses import replace

from ritmelli.audio.effects import LoadDeck
from ritmelli.features.library.state import LibraryState
from ritmelli.features.queue.on_audio_found import audio_found
from ritmelli.features.queue.on_audio_missing import audio_missing
from ritmelli.features.queue.ops import keep_trying_test as offline
from ritmelli.features.queue.ops.forget import forget
from ritmelli.features.queue.ops.keep_trying import LOOKUP, keep_trying
from ritmelli.features.queue.ops.went_on import went_on
from ritmelli.features.queue.state import QueueState
from ritmelli.kernel import Outcome, State
from ritmelli.storage.effects import AudioFound, AudioMissing, FindAudio


def test_the_file_of_the_record_is_the_reply_that_loads_the_deck() -> None:
    event = AudioFound(FindAudio("r1"), "memory:shelf:r1")
    load_deck = LoadDeck("memory:shelf:r1", 0.0, False, None, lane="deck.load")
    assert audio_found(State(), event) == Outcome(State(), reply_on=load_deck)


def test_offline_a_song_with_a_link_takes_the_deck_once_its_file_is_found() -> None:
    first, second = (FindAudio(each, lane=LOOKUP) for each in ("r1", "r2"))
    kept = (offline.SIMILAR, offline.SAVED, offline.MINE)
    queue = QueueState((*kept, replace(offline.SAVED, qid="q7"), offline.SECOND))
    video = replace(offline.LINKED, id="r2", youtube_id="abcdefghijk", link=None)
    start = State().put(LibraryState((offline.LINKED, video))).put(offline.LOADING)
    dropped = start.put(replace(offline.RETRYING, items=queue.items))
    waits = start.put(replace(queue, waiting=offline.WAITS))
    tried = keep_trying(dropped, offline.DOWN)
    assert tried == Outcome(waits, effects=(*offline.AGAIN, first))
    assert audio_missing(waits, AudioMissing(first)) == Outcome(waits, (second,))
    assert audio_missing(waits, AudioMissing(second)) == Outcome(waits)
    found = AudioFound(second, "r2.mp3")
    went = audio_found(waits, found)
    assert went.effects == (FindAudio("r2", lane="deck.load"),)
    assert went.state[QueueState].items == queue.items[1:-1]
    for late in (dropped, forget(waits, offline.SECOND.ref)):
        assert audio_found(late, found) == Outcome(late)


def test_offline_the_next_song_with_a_link_waits_and_the_queue_stays_in_order() -> None:
    items = (offline.SAVED, offline.SECOND, offline.MINE)
    went = went_on(offline.SHELF.put(offline.LOADING).put(QueueState(items=items)))
    tried = went and keep_trying(went.state, offline.DOWN)
    assert tried and tried.state[QueueState].items == items[1:]
    assert tried.effects[:-1] == offline.AGAIN

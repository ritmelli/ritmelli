from dataclasses import replace

import pytest

from ritmelli.features.autoplay.ops.order_by_tempo import order_by_tempo
from ritmelli.features.autoplay.state import AlbumTracksAsked, AutoplayState, VideoTempo
from ritmelli.features.library.state import Tempo
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.on_deck_changed_test import ONE, PLAN
from ritmelli.features.transition.on_resolve_failed import resolve_failed
from ritmelli.features.transition.state import Armed, NextChanged, TransitionState
from ritmelli.kernel import Outcome, State
from ritmelli.ports.clock.effects import Wait
from ritmelli.sources.effects import (
    FindAlbumTrack,
    Hit,
    Resolve,
    ResolveFailed,
    Similar,
)

SIMILAR = Entry("q20", "youtube:similarSSL2", "Two", similar=True)
CHOSEN = replace(SIMILAR, similar=False)
AFTER = Entry("q21", "youtube:similar0003", "Three", similar=True)
LOOKUP = Resolve(SIMILAR.ref, lane="transition.next")
REFUSED = ResolveFailed(LOOKUP, "similarSSL2: Video unavailable")
OFFLINE = ResolveFailed(LOOKUP, "<urlopen error [Errno 11001] getaddrinfo failed>")
CUT = ResolveFailed(LOOKUP, "('Connection aborted.', RemoteDisconnected())")
AGAIN = Wait(20.0, lane="transition.again:mock:one q20 youtube:similarSSL2")
UNMOVED = replace(AGAIN, lane=f"{AGAIN.lane} unmoved")
NO_ANSWER = (
    "no longer requested",
    "the youtube source quit without an answer",
    "[Errno 12] Cannot allocate memory",
    "[WinError 5] Access is denied",
    "EOF occurred in violation of protocol (_ssl.c:2406) (caused by SSLError('EOF",
    "[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed: self-signed",
    "SSLV3_ALERT_HANDSHAKE_FAILURE: The server may not support the current cipher list",
    "Error reading response: 0 bytes read (caused by <IncompleteRead: 0 bytes read>)",
    "Failed to extract any player response",
)
ON_AIR = State().put(PlaybackState(ONE, "playing"))


def _finding(first: Entry) -> State:
    queue = QueueState(items=(first, AFTER))
    return ON_AIR.put(queue).put(TransitionState(stage="finding", qid="q20"))


def test_the_entry_whose_lookup_the_internet_failed_is_tried_again() -> None:
    state = _finding(CHOSEN)
    due = state.put(TransitionState(stage="due"))
    for failed in (OFFLINE, CUT):
        assert resolve_failed(state, failed) == Outcome(due, effects=(AGAIN,))


def test_a_similar_entry_with_a_try_left_asks_it_and_waits_for_nothing() -> None:
    state, similar = _finding(SIMILAR), replace(LOOKUP, similar=True)
    left = replace(similar, attempt=2, until=15.0)
    for failed in (OFFLINE, REFUSED):
        tried = replace(failed, of=similar, again=left)
        assert resolve_failed(state, tried) == Outcome(state, reply_on=left)


def test_a_failed_lookup_keeps_the_transition_that_came_and_the_one_armed() -> None:
    finding = TransitionState(
        done=PLAN, stage="finding", qid="q20", armed=Armed(AFTER, PLAN)
    )
    state = _finding(CHOSEN).put(finding)
    due = replace(finding, stage="due", qid=None)
    assert resolve_failed(state, REFUSED) == Outcome(state.put(due))


def test_the_last_similar_song_stays_and_is_tried_again() -> None:
    for behind in ((), (replace(CHOSEN, qid="q1"),)):
        state = ON_AIR.put(QueueState(items=(SIMILAR, *behind)))
        finding = state.put(TransitionState(stage="finding", qid="q20"))
        due = state.put(TransitionState(stage="due"))
        assert resolve_failed(finding, REFUSED) == Outcome(due, effects=(UNMOVED,))


def test_a_similar_song_stays_when_the_source_gave_no_answer(
    pytestconfig: pytest.Config,
) -> None:
    state = _finding(SIMILAR)
    due = state.put(TransitionState(stage="due"))
    assert resolve_failed(state, CUT) == Outcome(due, effects=(AGAIN,))
    for reason in NO_ANSWER:
        failed = replace(REFUSED, reason=reason)
        assert resolve_failed(state, failed) == Outcome(due, effects=(UNMOVED,))
    sources = pytestconfig.rootpath / "src" / "ritmelli" / "sources"
    stopped, quits = (sources / name for name in ("run.py", "children.py"))
    assert "no longer requested" in stopped.read_text("utf-8")
    quit_line = 'raise SourceQuit(f"the {name} source quit without an answer")'
    assert quit_line in quits.read_text("utf-8")


def test_a_song_that_fits_the_tempo_goes_first_once_the_one_looked_up_fails() -> None:
    hit = Hit(AFTER.ref, AFTER.title, 200.0, None, None)
    fits = (VideoTempo(AFTER.ref, Tempo(121.0, 121.0)),)
    on_air = PlaybackState(replace(ONE, tempo=Tempo(120.0, 120.0)), "playing")
    autoplay = AutoplayState(found=(Similar(hit, "video"),), analyzed=fits)
    state = _finding(SIMILAR).put(on_air).put(autoplay)
    assert order_by_tempo(state).state[QueueState].items == (SIMILAR, AFTER)
    asked = (NextChanged(), AlbumTracksAsked((FindAlbumTrack(hit, "video"),)))
    for failed in (OFFLINE, replace(REFUSED, reason=NO_ANSWER[0])):
        left = resolve_failed(state, failed)
        assert left.state[QueueState].items == (AFTER, SIMILAR)
        assert (left.effects, left.events) == ((), asked)

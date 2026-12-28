from dataclasses import replace

from ritmelli.audio.effects import DeckStarted, LoadDeck, StopDeck
from ritmelli.features.library.state import Download, LibraryState
from ritmelli.features.playback.ops.stopped import stopped
from ritmelli.features.playback.state import PlaybackState, SwapAsked, Track
from ritmelli.features.queue.enqueue_download_test import PLAYING
from ritmelli.features.queue.on_deck_asked import deck_asked
from ritmelli.features.queue.on_deck_started import deck_started
from ritmelli.features.queue.on_resolve_failed import resolve_failed
from ritmelli.features.queue.on_skip_expired import skip_expired
from ritmelli.features.queue.on_waited import waited
from ritmelli.features.queue.ops.failed_in_a_row_test import LIVE
from ritmelli.features.queue.ops.went_ahead import went_ahead
from ritmelli.features.queue.skip import Skip
from ritmelli.features.queue.state import DeckAsked, Entry, QueueState, SkipExpired
from ritmelli.features.transition.state import DeckChanged
from ritmelli.kernel import Outcome, Rejected
from ritmelli.ports.clock.effects import Wait, Waited
from ritmelli.sources.effects import Resolve, ResolveFailed
from ritmelli.storage.effects import FindAudio

VIDEO = "abcdefghijk"
ENTRY = Entry("q1", LIVE, LIVE.removeprefix("youtube:"), video=VIDEO)
QUEUED = PLAYING.put(QueueState((ENTRY,)))


def test_a_file_that_beats_the_stream_answers_the_same_skip_unless_stopped() -> None:
    skip = went_ahead(QUEUED)
    assert skip and isinstance(skip.reply_on, Resolve)
    deck = skip.state[PlaybackState]
    assert deck.backup[0] is skip.reply_on
    retry = replace(skip.reply_on, attempt=2)
    retried = resolve_failed(skip.state, ResolveFailed(skip.reply_on, "busy", retry))
    assert retried.state[PlaybackState].backup[0] is retry
    track = Track(f"shelf:{VIDEO}", "Song Title")
    switch = DeckAsked(track, 0.0, False, replacing=deck.anchor, of=skip.reply_on)
    job = Download(LIVE, "download", track.title, "done", 1.0, None, VIDEO, False, 0)
    other = replace(job, id="mock:other", record_id="other")
    running = replace(job, status="running", record_id=None)
    busy = skip.state.put(LibraryState(downloads=(running,)))
    failed = resolve_failed(busy, ResolveFailed(skip.reply_on, "refused"))
    assert failed.state[PlaybackState].backup == ()
    saved = skip.state.put(LibraryState(downloads=(job, other)))
    paused = saved.put(replace(deck, status="paused", repeat=True))
    load = deck_asked(paused, switch)
    assert load.reply_on == FindAudio(VIDEO, lane="deck.load")
    assert load.events == (DeckChanged(moved=True),)
    assert load.state[PlaybackState].backup == ()
    assert load.state[PlaybackState].repeat
    assert load.state[PlaybackState].status == "paused"
    sent = saved.put(replace(deck, load_sent=True))
    for left in (stopped(saved)[0], sent, load.state):
        assert deck_asked(left, switch) == Outcome(left)
    started = DeckStarted(LoadDeck("memory:a", 0.0, False, None), 7, 0.0)
    assert deck_started(sent, started).events[-2] == SwapAsked(VIDEO)
    normal = deck_started(skip.state, started).events
    assert deck_started(busy, started).events == normal


def test_a_download_cannot_start_a_skip_that_timed_out_before_resolution() -> None:
    skip = went_ahead(QUEUED)
    assert skip and isinstance(skip.reply_on, Resolve)
    deadline = skip.effects[-1]
    assert deadline == Wait(20.0, lane="queue.skip")
    assert isinstance(deadline, Wait) and deadline.seconds == Skip.TIMEOUT
    elapsed = Waited(deadline, "")
    (timeout,) = waited(skip.state, elapsed).events
    assert isinstance(timeout, SkipExpired) and timeout.of is skip.reply_on
    expired = skip_expired(skip.state, timeout)
    assert expired.rejected == Rejected("kernel.timeout")
    assert expired.effects == (StopDeck(lane="deck.load"),)
    assert expired.state[PlaybackState].track is None
    assert expired.state[PlaybackState].backup == ()
    assert waited(PLAYING, elapsed) == Outcome(PLAYING)
    track = Track(f"shelf:{VIDEO}", "Song Title")
    old = skip.state[PlaybackState].anchor
    switch = DeckAsked(track, 0.0, False, replacing=old, of=skip.reply_on)
    assert deck_asked(expired.state, switch) == Outcome(expired.state)

from dataclasses import replace

from ritmelli.audio.effects import LoadDeck
from ritmelli.features.autoplay.ops.tempo_of import tempo_of
from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.library.ops.lufs_of import lufs_of
from ritmelli.features.library.ops.ref_by_id import ref_by_id
from ritmelli.features.playback.ops.clamped import clamped
from ritmelli.features.playback.ops.filled import filled
from ritmelli.features.playback.ops.started import NowPlaying
from ritmelli.features.playback.ops.waveform_key import keep_waveform
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.ops.follow import follow
from ritmelli.features.queue.ops.next_changed import next_changed
from ritmelli.features.queue.ops.retry import retry_before
from ritmelli.features.queue.ops.video_id import LINK_REFS
from ritmelli.features.queue.ops.video_of import ref_by_video
from ritmelli.features.queue.ops.wants_channel import wants_channel
from ritmelli.features.queue.state import ChannelWanted, QueueState
from ritmelli.kernel import Outcome, State
from ritmelli.sources.effects import Resolved
from ritmelli.storage.effects import AudioFound


def play_stream(state: State, found: Resolved | AudioFound, /) -> Outcome[NowPlaying]:
    deck, video = state[PlaybackState], ref_by_id(state, found)
    track = None if deck.track is None else filled(deck.track, found)
    if track and track.ref.startswith(LINK_REFS) and video:
        track = replace(
            track, video=video.removeprefix("youtube:"), tempo=tempo_of(state, video)
        )
    prior = None if deck.track is None else deck.track.video
    prior_title = None if deck.track is None else deck.track.title
    duration = None if track is None else track.duration
    start = 0.0 if deck.anchor is None else clamped(deck.anchor.seconds, duration)
    lufs = None if track is None else lufs_of(state, track.ref, video)
    load_deck = LoadDeck(
        found.stream,
        start,
        deck.repeat,
        lufs,
        video,
        keep_waveform=keep_waveform(found),
        paused=deck.status == "paused",
        retry_before=retry_before(track, state[QueueState].retries) if track else 0.0,
        lane="deck.load",
    )
    if track is None:
        return Outcome(state, reply_on=load_deck)
    anchor = None if deck.anchor is None else replace(deck.anchor, seconds=start)
    wanted = (ChannelWanted(),) if wants_channel(track) else ()
    told = state.put(replace(deck, track=track, anchor=anchor, load_sent=True))
    ap = told[AutoplayState]
    given = track.video != prior
    if given and ref_by_video(track.ref, track.video) != ap.counted:
        told = follow(told, track)
    elif track.title != prior_title and not track.similar and ap.found_of == track.ref:
        told = told.put(replace(ap, seed_title=track.title))
    events = (*wanted, *next_changed(state, told))
    return Outcome(told, events=events, reply_on=load_deck)

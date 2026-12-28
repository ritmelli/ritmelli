from dataclasses import replace

from ritmelli.audio.effects import LoadDeck
from ritmelli.features.autoplay.ops.songs import songs
from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.library.ops.lufs_of import lufs_of
from ritmelli.features.library.ops.ref_by_id import ref_by_id
from ritmelli.features.playback.ops.clamped import clamped
from ritmelli.features.playback.ops.filled import filled
from ritmelli.features.playback.ops.started import NowPlaying
from ritmelli.features.playback.ops.waveform_key import keep_waveform
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.ops.drop_similar import drop_entries
from ritmelli.features.queue.ops.follow import follow
from ritmelli.features.queue.ops.next_changed import next_changed
from ritmelli.features.queue.ops.video_of import ref_by_video
from ritmelli.features.queue.ops.wants_channel import wants_channel
from ritmelli.features.queue.state import ChannelWanted, QueueState
from ritmelli.kernel import Outcome, State
from ritmelli.sources.effects import Resolved
from ritmelli.storage.effects import AudioFound


def seeded_by(ap: AutoplayState, ref: str, title: str | None, /) -> bool:
    refilled = ap.found_of == ap.last_similar
    return ap.found_of == ref or (refilled and ap.seed_title == title)


def refresh_seed(state: State, track: Track, prior: str | None, /) -> State:
    keys = set(songs(track))
    gone = {
        item.qid
        for item in state[QueueState].items
        if item.similar and not item.pinned and keys.intersection(songs(item))
    }
    queue = drop_entries(state, gone)[QueueState]
    items = tuple(
        replace(item, seed_title=track.title)
        if item.similar and item.seed_title == prior
        else item
        for item in queue.items
    )
    seed = replace(state[AutoplayState], seed_title=track.title)
    return state.put(seed).put(replace(queue, items=items))


def play_stream(state: State, found: Resolved | AudioFound, /) -> Outcome[NowPlaying]:
    deck, video = state[PlaybackState], ref_by_id(state, found)
    track = None if deck.track is None else filled(deck.track, found)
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
        lane="deck.load",
    )
    if track is None:
        return Outcome(state, reply_on=load_deck)
    anchor = None if deck.anchor is None else replace(deck.anchor, seconds=start)
    wanted = (ChannelWanted(),) if wants_channel(track) else ()
    told = state.put(replace(deck, track=track, anchor=anchor, load_sent=True))
    ap = told[AutoplayState]
    given = track.video != prior
    ref = ref_by_video(track.ref, track.video)
    if given and ref != ap.counted:
        told = follow(told, track)
    elif track.title != prior_title and not track.similar:
        if seeded_by(ap, ref, prior_title):
            told = refresh_seed(told, track, prior_title)
    events = (*wanted, *next_changed(state, told))
    return Outcome(told, events=events, reply_on=load_deck)

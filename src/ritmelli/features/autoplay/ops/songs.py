import re
import unicodedata
from collections.abc import Iterable
from dataclasses import replace

from ritmelli.features.autoplay.ops.with_album_tracks import lookups, matches
from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.library.ops.video_left import video_left
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.ops.drop_similar import drop_entries
from ritmelli.features.queue.ops.video_of import video_of
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.kernel import State
from ritmelli.sources.effects import AlbumTrack

CREDITS_FROM = frozenset({"ft", "feat", "featuring", "prod"})
NOT_THE_SONG = frozenset(
    (
        "official oficial video videoclipe music musica audio lyrics lyric letra clipe clip"
        " hd 4k visualizer mv x e y and"
    ).split()
)


def _bare(text: str, /) -> str:
    folded = unicodedata.normalize("NFKD", text.lower())
    return "".join(each for each in folded if not unicodedata.combining(each))


def song(title: str, /) -> str:
    text = re.sub(r"[(\[\u3010][^)\]\u3011]*[)\]\u3011]", " ", _bare(title))
    words = set[str]()
    for part in re.split(r"\s[-\u2012\u2013\u2014]\s|\|", text):
        for word in re.findall(r"\w+", part):
            if word in CREDITS_FROM:
                break
            if word not in NOT_THE_SONG:
                words.add(word)
    return " ".join(sorted(words)) if len(words) >= 2 else ""


def songs(item: Entry | Track, /) -> tuple[str, ...]:
    titles = (
        (item.title, f"{item.channel} - {item.title}")
        if item.channel
        else (item.title,)
    )
    return tuple(key for key in map(song, titles) if key)


def drop_same_song(state: State, track: Track | None, /) -> State:
    if track is None:
        return state
    keys = set(songs(track))
    gone = {
        item.qid
        for item in state[QueueState].items
        if item.similar and not item.pinned and keys.intersection(songs(item))
    }
    return drop_entries(state, gone) if gone else state


def song_keys(albums: Iterable[AlbumTrack], *items: Entry | Track) -> tuple[str, ...]:
    tracks = (Track(a.ref, a.title, channel=a.artist) for a in albums)
    return tuple(key for track in (*items, *tracks) for key in songs(track))


def held_items(state: State, /) -> tuple[Entry | Track, ...]:
    track = state[PlaybackState].track
    return (*state[QueueState].items, *((track,) if track else ()))


def held_songs(state: State, /) -> set[str]:
    heard = (key for each in held_items(state) for key in songs(each))
    return {*state[AutoplayState].left_out_songs, *heard}


def leave_out_songs(state: State, items: Iterable[Entry | Track], /) -> State:
    known, heard = lookups(state), list[str]()
    for each in items:
        video = video_of(state, video_left(state, each.ref), each.video)
        heard += song_keys(matches(known, video).values(), each)
    return remember_songs(state, heard)


def remember_songs(state: State, heard: Iterable[str], /) -> State:
    autoplay = state[AutoplayState]
    left = tuple(dict.fromkeys((*autoplay.left_out_songs, *heard)))
    return state.put(replace(autoplay, left_out_songs=left))

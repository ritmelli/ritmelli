import re
import unicodedata
from collections.abc import Iterable
from dataclasses import replace

from ritmelli.features.autoplay.ops.artists import without_topic
from ritmelli.features.autoplay.ops.with_album_tracks import lookups, matches
from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.library.ops.video_left import video_left
from ritmelli.features.playback.state import PlaybackState, Track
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


def _parts(title: str, /) -> list[str]:
    text = re.sub(r"[(\[\u3010][^)\]\u3011]*[)\]\u3011]", " ", _bare(title))
    return re.split(r"\s[-\u2012\u2013\u2014]\s|\|", text)


def song(title: str, /) -> str:
    words = set[str]()
    for part in _parts(title):
        for word in re.findall(r"\w+", part):
            if word in CREDITS_FROM:
                break
            if word not in NOT_THE_SONG:
                words.add(word)
    return " ".join(sorted(words)) if len(words) >= 2 else ""


def _titles(item: Entry | Track, /) -> tuple[str, ...]:
    channel = without_topic(item.channel or "")
    artists = dict.fromkeys((channel, *channel.split(", ")))
    return tuple(f"{each} - {item.title}" for each in artists if each)


def songs(item: Entry | Track, /) -> tuple[str, ...]:
    return tuple(key for key in map(song, (item.title, *_titles(item))) if key)


def _tracks(albums: Iterable[AlbumTrack], /) -> list[Track]:
    return [Track(each.ref, each.title, channel=each.artist) for each in albums]


def song_keys(albums: Iterable[AlbumTrack], *items: Entry | Track) -> tuple[str, ...]:
    return tuple(key for track in (*items, *_tracks(albums)) for key in songs(track))


def by_artist(albums: Iterable[AlbumTrack], *items: Entry | Track) -> set[str]:
    named = [title for each in (*items, *_tracks(albums)) for title in _titles(each)]
    named += [each.title for each in items if len(_parts(each.title)) > 1]
    return {key for key in map(song, named) if key}


def held_items(state: State, /) -> tuple[Entry | Track, ...]:
    track = state[PlaybackState].track
    return (*state[QueueState].items, *((track,) if track else ()))


def held_video(state: State, item: Entry | Track, /) -> str:
    return video_of(state, video_left(state, item.ref), item.video)


def held_songs(state: State, /) -> set[str]:
    heard = (key for each in held_items(state) for key in songs(each))
    return {*state[AutoplayState].left_out_songs, *heard}


def leave_out_songs(state: State, items: Iterable[Entry | Track], /) -> State:
    known, heard = lookups(state), list[str]()
    for each in items:
        heard += song_keys(matches(known, held_video(state, each)).values(), each)
    return remember_songs(state, heard)


def remember_songs(state: State, heard: Iterable[str], /) -> State:
    autoplay = state[AutoplayState]
    left = tuple(dict.fromkeys((*autoplay.left_out_songs, *heard)))
    return state.put(replace(autoplay, left_out_songs=left))

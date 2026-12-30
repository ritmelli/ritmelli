from dataclasses import replace

from ritmelli.features.autoplay.on_similar_asked import similar_asked
from ritmelli.features.autoplay.on_similar_found import similar_found
from ritmelli.features.autoplay.on_similar_found_test import (
    ASKED,
    RECORD,
    entry,
    similar,
)
from ritmelli.features.autoplay.ops.refuse import refuse_with_songs
from ritmelli.features.autoplay.state import (
    AutoplayState,
    SimilarAsked,
    VideoAlbumTrack,
    VideoTempo,
)
from ritmelli.features.library.state import AnalysisAsked, LibraryState, Tempo
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.state import NextChanged
from ritmelli.kernel import State
from ritmelli.sources.effects import AlbumTrack, Hit, Similar, SimilarFound

SEED = PlaybackState(Track("youtube:seed0000000", "Seed"), "playing")
OTHER = similar("other000001")


def _video(video: str, title: str, channel: str, /) -> Similar:
    return Similar(Hit(f"youtube:{video}", title, 200.0, channel, None), "song")


def _queued(state: State, /) -> list[str]:
    return [each.ref for each in state[QueueState].items]


CLIP = _video("clipaa00001", "Aa - Bb (Official Video)", "AaVEVO")
LYRICS = _video("lyricaa0001", "Aa - Bb (Lyrics)", "Words")


def test_the_radio_leaves_out_the_song_on_the_deck_by_its_artist_and_title() -> None:
    deck = Track("youtube:seed0000000", "Aa Bb - Cc (Official Video)", 200.0, "Aa Bb")
    start = State().put(PlaybackState(deck, "playing"))
    channels = ("Aa Bb", "Dd, Aa Bb", "Aa Bb - Topic")
    copies = (_video(f"songcc0000{n}", "Cc", c) for n, c in enumerate(channels))
    radio = (*copies, OTHER)
    done = similar_found(start, SimilarFound(ASKED, radio))
    assert _queued(done.state) == [OTHER.hit.ref]


def test_of_the_clip_and_the_lyrics_of_one_song_only_the_first_comes_in() -> None:
    done = similar_found(State().put(SEED), SimilarFound(ASKED, (CLIP, LYRICS, OTHER)))
    assert _queued(done.state) == [CLIP.hit.ref, OTHER.hit.ref]


def test_a_song_queued_removed_or_played_stays_out_of_the_next_answers() -> None:
    clip = entry("q9", "clipaa00001")
    clip = replace(clip, title=CLIP.hit.title, channel=CLIP.hit.channel)
    answer = SimilarFound(ASKED, (LYRICS, OTHER))
    first = similar_found(State().put(SEED).put(QueueState(items=(clip,))), answer)
    left = replace(first.state[QueueState], items=first.state[QueueState].items[1:])
    second = similar_found(refuse_with_songs(first.state.put(left), (clip,)), answer)
    played = Track("youtube:clipcc00001", "Cc - Dd (Official Video)", 200.0, "CcVEVO")
    deck = second.state.put(PlaybackState(played, "playing"))
    started = similar_asked(deck, SimilarAsked(new_track=True)).state
    moved = started.put(PlaybackState(Track("youtube:next0000001", "Next"), "playing"))
    lyrics = _video("lyriccc0001", "Cc - Dd (Lyrics)", "Words")
    later = SimilarFound(ASKED, (LYRICS, lyrics, similar("other000002")))
    third = similar_found(moved, later)
    queues = [_queued(each.state) for each in (first, second, third)]
    once = [OTHER.hit.ref]
    assert queues == [[clip.ref, *once], once, [*once, "youtube:other000002"]]


def test_the_entries_of_an_older_list_go_first_in_the_new_one_in_its_order() -> None:
    names = [f"{name:0<11}" for name in ("aa", "cc", "bb", "xx")]
    older = tuple(map(similar, names, ("song", "video", "video", "song")))
    album = AlbumTrack("youtube:album000000c", "cc", None, None, 200.0)
    looked_up = (VideoAlbumTrack(older[1].hit.ref, album),)
    swapped = replace(entry("q2", names[1]), ref=album.ref)
    mine = Entry("q0", "youtube:mine0000000", "Mine")
    items = (mine, entry("q1", names[2], "video"), swapped, entry("q3", names[0]))
    start = State().put(QueueState(items, played=(older[3].hit.ref,), next_qid=4))
    start = start.put(AutoplayState(found=older, looked_up=looked_up))
    answer = SimilarFound(ASKED, (older[0], similar("n1000000000")))
    after = similar_found(start, answer).state
    assert after[AutoplayState].found == (*older[:3], answer.tracks[1])


def test_with_no_tempo_a_new_radio_keeps_the_five_similar_entries_queued() -> None:
    names = [f"{name:0<11}" for name in "aa bb cc dd ee n0 n1 n2 n3".split()]
    items = tuple(entry(f"q{n}", name) for n, name in enumerate(names[:5]))
    start = State().put(QueueState(items, next_qid=5))
    start = start.put(AutoplayState(found=tuple(map(similar, names[:5]))))
    radio = tuple(map(similar, (*names[5:7], names[2], *names[7:], names[4])))
    after = similar_found(start, SimilarFound(ASKED, radio)).state
    assert [each.title for each in after[QueueState].items] == names[:5]


def test_a_song_found_on_the_shelf_with_no_tempo_is_asked_with_the_answer() -> None:
    seed = VideoTempo(ASKED.ref, Tempo(100.0, 100.0))
    start = State().put(SEED).put(AutoplayState(analyzed=(seed,), settled=True))
    start = start.put(LibraryState(shelf=(RECORD,)))
    answer = SimilarFound(ASKED, (similar("onshelf0000"),))
    events = (NextChanged(), AnalysisAsked(RECORD))
    assert similar_found(start, answer).events == events

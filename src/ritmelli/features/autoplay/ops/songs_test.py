from dataclasses import replace

from ritmelli.features.autoplay.ops.songs import drop_same_song, songs
from ritmelli.features.playback.state import Track
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.kernel import State

BRACKETS = "Aa Bb (Cc) Dd (Ee) [Ff] Gg [Hh] \u3010Ii\u3011 Jj \u3010Kk\u3011 (Ll"
WORDS = (
    "Official Oficial Video Videoclipe Music Musica Audio Lyrics Lyric Letra Clipe Clip"
    " HD 4K Visualizer MV x e y and"
)
PARTS = (
    "Aa ft Zz - Bb feat Zz \u2012 Cc featuring Zz \u2013 Dd prod Zz \u2014 Ee ft Zz"
    " | Ff ft Zz|Gg Hh | Jj ft Zz- Kk ft Zz -Ll"
)
KEYS = (
    (f"{BRACKETS} {WORDS}", None, ("aa bb dd gg jj ll",)),
    (PARTS, "Ii", ("aa bb cc dd ee ff gg hh jj", "aa bb cc dd ee ff gg hh ii jj")),
    ("Bb", "Éa", ("bb ea",)),
)


def test_the_song_keys_of_a_title_and_of_its_channel_as_v070_made_them() -> None:
    for title, channel, keys in KEYS:
        assert songs(Entry("q1", "mock:one", title, channel=channel)) == keys, title


def test_a_new_song_key_only_removes_unpinned_suggestions_of_that_song() -> None:
    chosen = Entry("q1", "mock:chosen", "Song Title")
    clip = replace(chosen, qid="q2", ref="mock:clip", similar=True)
    pinned = replace(clip, qid="q3", pinned=True)
    other = replace(clip, qid="q4", title="Other Track")
    queue = QueueState((chosen, clip, pinned, other))
    state = State().put(queue)
    assert drop_same_song(state, None) == state
    heard = Track("mock:deck", "Song Title", channel="Artist")
    assert drop_same_song(state, heard)[QueueState].items == (chosen, pinned, other)
    assert drop_same_song(State(), heard) == State()

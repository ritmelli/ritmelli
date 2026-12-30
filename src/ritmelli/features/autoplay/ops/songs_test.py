from ritmelli.features.autoplay.ops.songs import by_artist, songs
from ritmelli.features.queue.state import Entry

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
    ("Cc Dd", "Aa, Bb - Topic", ("cc dd", "aa bb cc dd", "aa cc dd", "bb cc dd")),
)


def test_the_song_keys_of_a_title_and_of_each_artist_of_its_channel() -> None:
    for title, channel, keys in KEYS:
        assert songs(Entry("q1", "mock:one", title, channel=channel)) == keys, title
    assert not by_artist((), Entry("q1", "mock:one", "Aa", channel="Aa"))

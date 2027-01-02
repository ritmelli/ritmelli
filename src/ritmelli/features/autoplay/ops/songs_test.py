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
    ("Bb Aa", "Aa Bb", ("aa bb", "aa bb - bb aa")),
    ("X", "Aa, Bb", ("aa bb", "aa bb - x", "aa - x", "bb - x")),
    ("(Aa)", "Bb", ("(aa) bb",)),
    ("Aa - Video", "Aa", ("aa - video",)),
    ("Aa - Video", "Cc", ("aa cc",)),
    ("Video - Aa", "Cc", ("aa cc",)),
    ("Aa Bb - Video | HD", "Cc", ("aa bb", "aa bb cc", "aa bb - video")),
    ("Aa - Aa Video | HD (Bb)", "AaVEVO", ("aa aavevo", "aa - aa")),
    ("X | HD", "Aa", ("aa - x",)),
    ("Aa", "X", ("x - aa",)),
    ("Aa", "Bb - Cc", ("aa bb cc",)),
)


def test_the_song_keys_of_a_title_and_of_each_artist_of_its_channel() -> None:
    for title, channel, keys in KEYS:
        assert songs(Entry("q1", "mock:one", title, channel=channel)) == keys, title
    assert by_artist((), Entry("q1", "mock:one", "Aa", channel="Aa")) == {"aa - aa"}
    apart = [Entry("q1", "mock:one", each, channel="Aa Bb") for each in ("X", "Video")]
    assert by_artist((), *apart) == {"aa bb - x", "aa bb - video"}

from ritmelli.features.autoplay.ops.artists import artists
from ritmelli.features.queue.state import Entry

SEPARATED = (
    "Aa (Band), Bb [Live] & Cc + Dd / Ee x Ff e Gg y Hh and Ii feat. Jj ft. Kk"
    " featuring Ll with Mm part. Nn"
)
READ = (
    ("Song", SEPARATED, None, "aa bb cc dd ee ff gg hh ii jj kk ll mm nn"),
    ("Oo -Mm- Nn - Song (feat. Pp) Live", "Zoé 21 - Topic", None, "zoe21 oommnn pp"),
    ("Qq \u2013 Song [ft. Rr] HD", "VevoLabelVEVO", "video", "vevolabel qq rr"),
    ("Ss- Topic \u2014 Song featuring Tt (Video) feat.Uu", None, None, "sstopic tt"),
    (
        "Uu \u2012 Song - Remix feat. Vv - Topic X [Official Video] HD",
        "Ww - Topic ",
        "song",
        "ww uu vvtopicx",
    ),
    ("Ww - Song ft. Xx (featuring Yy) [with Zz]", "Lyrics", "upload", "ww xx yy zz"),
)


def test_the_names_of_the_channel_and_of_the_title_as_v070_read_them() -> None:
    for title, channel, kind, names in READ:
        found = artists(Entry("q1", "mock:one", title, channel=channel, kind=kind))
        assert found == frozenset(names.split()), title

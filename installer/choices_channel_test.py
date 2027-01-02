from choices_test import ROOT, in_the_policy
from ytmusicapi.constants import YTM_DOMAIN

from ritmelli.features.library.ops.youtube_check import PROBE
from ritmelli.sources.youtube.warm import ROBOTS


def test_the_channel_lookup_includes_the_song_paused_while_loading() -> None:
    pt = (
        "um canal no YouTube Music pelo identificador da música atual no prato "
        "(mesmo quando pausada)"
    )
    en = (
        "a channel on YouTube Music using the ID of the current song on the deck "
        "(even when paused)"
    )
    assert pt in " ".join(in_the_policy("pt"))
    assert en in " ".join(in_the_policy("en"))
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    privacy = readme.split("## Privacy\n")[1].split("\n## ")[0]
    assert en in " ".join(privacy.split())


def test_the_policy_names_what_the_warm_up_and_the_check_of_youtube_open() -> None:
    robots, home, probe = (
        address.removeprefix("https://").removeprefix("www.")
        for address in (ROBOTS, YTM_DOMAIN, PROBE)
    )
    pt = " ".join(in_the_policy("pt"))
    assert f"({robots} e a página inicial de {home})" in pt
    assert (
        f"para conferir se o YouTube responde ({probe}), "
        "depois de uma busca que falhou ou quando você pede;"
    ) in pt
    en = " ".join(in_the_policy("en"))
    assert f"({robots} and the home page of {home})" in en
    assert (
        f"to check whether YouTube answers ({probe}), "
        "after a search that failed or when you ask for it;"
    ) in en

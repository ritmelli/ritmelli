import os
import re
from collections.abc import Callable
from pathlib import Path

import pytest
from yt_dlp.utils import DownloadError, UnavailableVideoError

from ritmelli.sources.youtube import client
from ritmelli.sources.youtube.direct_link_test import (
    ID,
    M4A,
    OLD,
    TUBE,
    closed,
    cuts,
    kept,
)
from ritmelli.sources.youtube.direct_link_test import one_id as one_id
from ritmelli.sources.youtube.direct_link_test import site as site
from ritmelli.sources.youtube.download import download
from ritmelli.sources.youtube.download_test import no_real_priority as no_real_priority
from ritmelli.sources.youtube.fakes_test import FakeMusic, plant_music
from ritmelli.sources.youtube.fakes_test import attested_apart as attested_apart

OWN = re.compile(rf"{ID}~[0-9a-f]{{16}}\.(webm|m4a)")


def denied(*_: object) -> None:
    raise PermissionError("another program or the folder says no")


@pytest.mark.timeout(10)
def test_a_video_of_youtube_has_no_byte_of_what_was_in_a_folder_it_may_not_list(
    one_id: None, monkeypatch: pytest.MonkeyPatch, site: str, tmp_path: Path
) -> None:
    live, embed = f"https://www.youtube.com/live/{ID}", f"{site}embeds/embed/{ID}"
    links = (ID, live, embed, M4A)
    monkeypatch.setattr(os, "scandir", denied)
    for old, data in ((f"{ID}.webm", OLD), (f"{ID}.webm.part", OLD[:900])):
        folder = tmp_path / old
        folder.mkdir()
        (folder / old).write_bytes(data)
        saved = [download(link, folder, lambda _: None) for link in links]
        hit = client.hit(ID, "Youtube", None, None)
        assert [each["hit"] for each in saved] == [hit] * len(links)
        names = {name for each in saved if OWN.fullmatch(name := str(each["file"]))}
        assert len(names) == len(links)
        assert {name for name in names if name.endswith(".m4a")} == {saved[-1]["file"]}
        assert kept(folder) == {old: data} | dict.fromkeys(names, TUBE)


def test_a_cut_download_of_youtube_takes_away_its_own_files_and_no_other(
    one_id: None, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    unlink, refused = Path.unlink, False
    others = {f"{ID}.webm.part": OLD[:9], f"{ID}~{'0' * 16}.webm.part": TUBE[:9]}
    for name, data in others.items():
        (tmp_path / name).write_bytes(data)

    def held(file: Path) -> None:
        if file.suffix == ".part":
            denied()
        unlink(file)

    def first_held(file: Path) -> None:
        nonlocal refused
        if not refused:
            refused = True
            denied()
        unlink(file)

    def closed_in_parts(done: float) -> None:
        [part] = {each.name for each in tmp_path.iterdir()} - others.keys()
        for end in (".ytdl", ".part-Frag1", ""):
            (tmp_path / part).with_suffix(end).touch()
        closed(done)

    ends: list[tuple[type[Exception], str, Callable[[float], None], list[int]]] = [
        (UnavailableVideoError, ID, closed_in_parts, []),
        (DownloadError, M4A, lambda _: None, [1500]),
    ]
    for error, link, progress, cut in ends:
        cuts.extend(cut)
        with pytest.raises(error, match=r"the app closed|bytes read"):
            download(link, tmp_path, progress)
        assert kept(tmp_path) == others
    refusals = [
        (Path, "unlink", held, 1),
        (os, "scandir", denied, 4),
        (Path, "unlink", first_held, 1),
    ]
    for place, name, refusal, files in refusals:
        with monkeypatch.context() as patched:
            patched.setattr(place, name, refusal)
            with pytest.raises(UnavailableVideoError, match="the app closed"):
                download(ID, tmp_path, closed_in_parts)
        left = dict(kept(tmp_path).items() - others.items())
        assert len(left) == files
        assert all(map(OWN.match, left))
        others |= left
    whole = str(download(ID, tmp_path, lambda _: None)["file"])
    assert kept(tmp_path) == others | {whole: TUBE}


@pytest.mark.parametrize("refusal", ["", "the app closed", "you are not a bot"])
def test_downloads_that_end_during_another_keep_their_files_also_when_it_fails(
    refusal: str,
    one_id: None,
    monkeypatch: pytest.MonkeyPatch,
    site: str,
    tmp_path: Path,
) -> None:
    plant_music(monkeypatch, FakeMusic("visitor-1", {"song": {ID: {}}}))
    links = {ID: TUBE, f"{site}{ID}.en.mp3": f"/{ID}.en.mp3".encode()}
    parts, ended = list[str](), dict[str, bytes]()

    def others_end(_: float) -> None:
        if ended:
            return
        parts.extend(each.name for each in tmp_path.iterdir())
        for link, sound in links.items():
            ended[str(download(link, tmp_path, lambda _: None)["file"])] = sound
        if refusal:
            raise RuntimeError(refusal)

    if refusal == "the app closed":
        with pytest.raises(RuntimeError, match=refusal):
            download(ID, tmp_path, others_end)
    else:
        whole = str(download(ID, tmp_path, others_end)["file"])
        assert (parts == [f"{whole}.part"]) is not bool(refusal)
        ended[whole] = TUBE
    assert kept(tmp_path) == ended
    assert len(ended) == (2 if refusal == "the app closed" else 3)

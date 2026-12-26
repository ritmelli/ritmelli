import contextlib
import ctypes
import filecmp
import re
import sqlite3
import sys
from collections.abc import Callable, Generator, Mapping
from pathlib import Path
from typing import Any, cast

from yt_dlp.postprocessor.common import PostProcessor

from ritmelli.kernel import Constant
from ritmelli.sources.youtube import address, attested, client, failures, ids

BELOW_NORMAL_PRIORITY_CLASS = 0x00004000
WAIT = Constant(60, "s", why="The turn before can read long songs of a slow disk.")

Saved = tuple[Path, dict[str, Any]]


@contextlib.contextmanager
def turn(folder: Path) -> Generator[None]:
    """One download at a time, of all processes, takes a name or ends well. It is a
    lock of SQLite on an empty file: the system lets go of it when the process dies."""
    try:
        with contextlib.closing(sqlite3.connect(folder / ".turn", timeout=WAIT)) as db:
            db.execute("BEGIN IMMEDIATE")
            yield
    except sqlite3.Error as error:
        raise OSError(f"no turn in the library folder: {error}") from error


def _mark(file: Path) -> Path:
    return file.with_suffix(".taken")


def _free(folder: Path, video: str) -> Path:
    """yt-dlp goes on with any whole file or .part of its name, and nothing in one tells
    its site. So the name is one of no file, and the mark holds it until the end."""
    folder.mkdir(parents=True, exist_ok=True)
    fresh, number = folder / video, 1
    with turn(folder):
        while any(folder.glob(f"{fresh.name}.*")):
            number += 1
            fresh = folder / f"{video}~{number}"
        _mark(fresh).touch()
    return fresh


class IdOfLinkPP(PostProcessor):
    """Gives the video its id before yt-dlp names the file by it."""

    def __init__(self, link: str) -> None:
        super().__init__()
        self.link = link
        self.fresh: Path | None = None

    def run(self, information: Any) -> tuple[list[str], Any]:
        extractor = information.get("extractor_key")
        named = ids.id_of(information["id"], extractor, self.link)
        if extractor == ids.YOUTUBE and not self.get_param("nopart"):
            template = self.get_param("outtmpl")
            self.fresh = _free(Path(template["default"]).parent, named)
            template["default"] = f"{self.fresh}.%(ext)s"
        return [], information | {"id": named}


def _clear(fresh: Path) -> None:
    """With no turn, so the mark goes last: a file with no mark is one that stays."""
    left = fresh.parent.glob(f"{fresh.name}.*")
    for each in sorted(left, key=lambda file: file == _mark(fresh)):
        with contextlib.suppress(OSError):
            each.unlink()


def _ended(file: Path, video: str) -> Path:
    """The same bytes again leave one file of the video, with no mark: no download
    removes it, and a deck can hold it. The eight digits of a hash of id_of are no
    number here. With no turn, or a file that does not open, this one stays."""
    if not _mark(file).exists():
        return file
    own = re.compile(rf"{video}(~\d{{1,7}})?")
    with contextlib.suppress(OSError), turn(file.parent):
        _mark(file).unlink()
        there = {*file.parent.iterdir()} - {file}
        whole = [e for e in there if own.fullmatch(e.stem) and _mark(e) not in there]
        if same := [each for each in whole if filecmp.cmp(each, file, shallow=False)]:
            file.unlink()
            return min(same)
    return file


def _refused(error: Exception) -> bool:
    return failures.kind(error) == "bot"


def _ask(url: str, chosen: dict[str, Any], **more: object) -> Saved:
    naming = IdOfLinkPP(url)
    try:
        return _asked(naming, chosen, **more)
    except Exception:
        if naming.fresh:
            _clear(naming.fresh)
        raise


def _asked(naming: IdOfLinkPP, chosen: dict[str, Any], **more: object) -> Saved:
    ydl = client.YoutubeDL(cast(Any, chosen | more))
    ydl.add_post_processor(naming, when="pre_process")
    info: Any = ydl.extract_info(naming.link, download=True)
    if info.get("entries"):
        info = info["entries"][0]
    file = Path(ydl.prepare_filename(info))
    if not file.exists():
        raise RuntimeError("the download finished without an audio file")
    return file, client.trimmed(info)


def _ask_again(url: str, chosen: dict[str, Any], refusal: Exception) -> Saved:
    try:
        visitor, trusted = address.fast_visitor()
        fast = address.stream_options(True, visitor)["extractor_args"]
    except Exception:
        raise refusal from None
    try:
        file, kept = _ask(url, chosen, extractor_args=fast)
    except Exception as error:
        failures.reason(error, "download", fast=True, attested=trusted, recovered=False)
        if _refused(error):
            attested.forget(visitor)
        raise
    return file, kept | {"channel": client.channel_of(kept["id"])}


def _save(url: str, chosen: dict[str, Any], temporary: bool) -> Saved:
    try:
        return _ask(url, chosen)
    except Exception as error:
        saved: Saved | None = None
        try:
            if temporary or not _refused(error):
                raise
            saved = _ask_again(url, chosen, error)
            return saved
        finally:
            first = {"fast": False, "attested": False, "recovered": saved is not None}
            failures.reason(error, "download", **first)


def download(
    target: str,
    folder: Path,
    progress: Callable[[float], None],
    *,
    temporary: bool = False,
) -> dict[str, object]:
    url = ids.target(target)
    video = ids.video_id(url) if temporary else None
    if sys.platform == "win32":
        kernel = ctypes.windll.kernel32
        process = ctypes.c_void_p(kernel.GetCurrentProcess())
        kernel.SetPriorityClass(process, BELOW_NORMAL_PRIORITY_CLASS)

    def hook(status: Mapping[str, Any]) -> None:
        if video is not None:
            info: Mapping[str, Any] = status.get("info_dict") or {}
            if info.get("id") != video or info.get("ext") != "webm":
                return
        total = status.get("total_bytes") or status.get("total_bytes_estimate")
        if status["status"] == "downloading" and (total or video is not None):
            progress(status["downloaded_bytes"] / total if total else 0.0)

    chosen = client.options() | {
        "noplaylist": True,
        "playlist_items": "1",
        "noprogress": True,
        "format": "bestaudio/best",
        "outtmpl": str(folder / "%(id)s.%(ext)s"),
        "progress_hooks": [hook],
    }
    if temporary:
        chosen["nopart"] = True
    file, kept = _save(url, chosen, temporary)
    channel = kept["channel"] or kept["uploader"]
    return {
        "hit": client.hit(kept["id"], kept["title"], kept["duration"], channel),
        "file": _ended(file, kept["id"]).name,
    }

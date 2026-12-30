import ctypes
import shutil
import sys
from collections.abc import Callable, Generator, Mapping
from contextlib import contextmanager
from pathlib import Path
from typing import Any, cast
from uuid import uuid4

from yt_dlp.postprocessor.common import PostProcessor

from ritmelli.sources.youtube import address, attested, client, failures, ids

BELOW_NORMAL_PRIORITY_CLASS = 0x00004000

Saved = tuple[Path, dict[str, Any]]


class IdOfLinkPP(PostProcessor):
    """Gives the video its id before yt-dlp names the file by it, and one of YouTube the
    options of its own file: only here is the site of the video known."""

    def __init__(self, link: str, ydl: Any, own: Mapping[str, object]) -> None:
        super().__init__()
        self.link = link
        self.ydl = ydl
        self.own = own

    def run(self, information: Any) -> tuple[list[str], Any]:
        extractor = information.get("extractor_key")
        if extractor == ids.YOUTUBE:
            self.ydl.params.update(self.own)
        named = ids.id_of(information["id"], extractor, self.link)
        return [], information | {"id": named}


def _refused(error: Exception) -> bool:
    return failures.kind(error) == "bot"


@contextmanager
def _own_file(library: Path | None) -> Generator[Mapping[str, object]]:
    """In the library, a video of YouTube has a file name that no other site gives, and
    that no version before this one gave. Each try downloads in a folder of its own, and
    only a whole file gets the name. The first one keeps it: the deck may have it open.
    """
    if library is None:
        yield {}
        return
    parts = library / f"{uuid4().hex}.part"
    try:
        yield {
            "outtmpl": {"default": "%(id)s.youtube.%(ext)s"},
            "paths": {"home": str(library), "temp": parts.name},
            "overwrites": False,
        }
    finally:
        shutil.rmtree(parts, ignore_errors=True)


def _ask(
    url: str, chosen: dict[str, Any], library: Path | None, **more: object
) -> Saved:
    ydl = client.YoutubeDL(cast(Any, chosen | more))
    with _own_file(library) as own:
        ydl.add_post_processor(IdOfLinkPP(url, ydl, own), when="pre_process")
        info: Any = ydl.extract_info(url, download=True)
    if info.get("entries"):
        info = info["entries"][0]
    file = Path(ydl.prepare_filename(info))
    if not file.exists():
        raise RuntimeError("the download finished without an audio file")
    return file, client.trimmed(info)


def _ask_again(
    url: str, chosen: dict[str, Any], library: Path, refusal: Exception
) -> Saved:
    try:
        visitor, trusted = address.fast_visitor()
        fast = address.stream_options(True, visitor)["extractor_args"]
    except Exception:
        raise refusal from None
    try:
        file, kept = _ask(url, chosen, library, extractor_args=fast)
    except Exception as error:
        failures.reason(error, "download", fast=True, attested=trusted, recovered=False)
        if _refused(error):
            attested.forget(visitor)
        raise
    return file, kept | {"channel": client.channel_of(kept["id"])}


def _save(url: str, chosen: dict[str, Any], library: Path | None) -> Saved:
    try:
        return _ask(url, chosen, library)
    except Exception as error:
        saved: Saved | None = None
        try:
            if library is None or not _refused(error):
                raise
            saved = _ask_again(url, chosen, library, error)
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
    file, kept = _save(url, chosen, None if temporary else folder)
    channel = kept["channel"] or kept["uploader"]
    return {
        "file": file.name,
        "hit": client.hit(kept["id"], kept["title"], kept["duration"], channel),
    }

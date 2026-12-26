import contextlib
import ctypes
import filecmp
import os
import sys
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any, cast

from yt_dlp.postprocessor.common import PostProcessor

from ritmelli.sources.youtube import address, attested, client, failures, ids

BELOW_NORMAL_PRIORITY_CLASS = 0x00004000

Saved = tuple[Path, dict[str, Any]]


def _mark(fresh: Path) -> Path:
    return fresh.with_name(f"{fresh.name}.taken")


def _free(folder: Path, video: str) -> Path:
    """The mark holds the name until the download ends, so two at once get two names."""
    folder.mkdir(parents=True, exist_ok=True)
    fresh, number = folder / video, 1
    while True:
        if not any(folder.glob(f"{fresh.name}.*")):
            with contextlib.suppress(FileExistsError):
                _mark(fresh).touch(exist_ok=False)
                return fresh
        number += 1
        fresh = folder / f"{video}~{number}"


class NamingPP(PostProcessor):
    """Gives the video its id before yt-dlp names the file by it. yt-dlp goes on with
    any whole file or .part of that name, and nothing in one tells its site. So a video
    of YouTube gets a name that no file of the folder has. A temporary download, which
    has nopart, has a folder of its own and keeps the name its reader waits for."""

    fresh: Path | None = None

    def __init__(self, link: str) -> None:
        super().__init__()
        self.link = link

    def run(self, information: Any) -> tuple[list[str], Any]:
        extractor = information.get("extractor_key")
        named = ids.id_of(information["id"], extractor, self.link)
        if extractor == ids.YOUTUBE and not self.get_param("nopart"):
            template = self.get_param("outtmpl")
            self.fresh = _free(Path(template["default"]).parent, named)
            template["default"] = f"{self.fresh}.%(ext)s"
        return [], information | {"id": named}


def _clear(fresh: Path) -> None:
    for left in fresh.parent.glob(f"{fresh.name}.*"):
        with contextlib.suppress(OSError):
            left.unlink()


def _only(fresh: Path, file: Path, video: str) -> Path:
    """The same bytes again leave one file: the one that was whole first, which a deck
    can hold. Only a later one goes, so two downloads at once never drop both."""
    with contextlib.suppress(OSError):
        _mark(fresh).unlink()
        files = file.parent.glob(f"{video}*{file.suffix}")
        same = [each for each in files if filecmp.cmp(each, file)]
        first = min(same, key=os.path.getmtime)
        if os.path.getmtime(first) < os.path.getmtime(file):
            file.unlink()
            return first
    return file


def _refused(error: Exception) -> bool:
    return failures.kind(error) == "bot"


def _ask(url: str, chosen: dict[str, Any], **more: object) -> Saved:
    ydl = client.YoutubeDL(cast(Any, chosen | more))
    naming = NamingPP(url)
    ydl.add_post_processor(naming, when="pre_process")
    try:
        info: Any = ydl.extract_info(url, download=True)
        if info.get("entries"):
            info = info["entries"][0]
        file = Path(ydl.prepare_filename(info))
        if not file.exists():
            raise RuntimeError("the download finished without an audio file")
    except Exception:
        if naming.fresh:
            _clear(naming.fresh)
        raise
    if naming.fresh:
        file = _only(naming.fresh, file, info["id"])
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
        "file": file.name,
        "hit": client.hit(kept["id"], kept["title"], kept["duration"], channel),
    }

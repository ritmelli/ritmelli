import ctypes
import sys
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any, cast

from yt_dlp.postprocessor.common import PostProcessor

from ritmelli.sources.youtube import address, attested, client, failures, ids

BELOW_NORMAL_PRIORITY_CLASS = 0x00004000

Saved = tuple[Path, dict[str, Any]]


class IdOfLinkPP(PostProcessor):
    """Gives the video its id before yt-dlp names the file by it."""

    def __init__(self, link: str) -> None:
        super().__init__()
        self.link = link

    def run(self, information: Any) -> tuple[list[str], Any]:
        extractor = information.get("extractor_key")
        named = ids.id_of(information["id"], extractor, self.link)
        return [], information | {"id": named}


def _live(info: Mapping[str, Any], **_: object) -> str | None:
    return "a live video has no end" if info.get("is_live") else None


def _refused(error: Exception) -> bool:
    return failures.kind(error) == "bot"


def _ask(url: str, chosen: dict[str, Any], **more: object) -> Saved:
    ydl = client.YoutubeDL(cast(Any, chosen | more))
    ydl.add_post_processor(IdOfLinkPP(url), when="pre_process")
    info: Any = ydl.extract_info(url, download=True)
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
        chosen["match_filter"] = _live
    file, kept = _save(url, chosen, temporary)
    channel = kept["channel"] or kept["uploader"]
    return {
        "file": file.name,
        "hit": client.hit(kept["id"], kept["title"], kept["duration"], channel),
    }

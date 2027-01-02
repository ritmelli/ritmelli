import ctypes
import sys
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any, cast

from yt_dlp.networking import Request
from yt_dlp.postprocessor.common import PostProcessor

from ritmelli.sources.youtube import address, attested, client, failures, ids

BELOW_NORMAL_PRIORITY_CLASS = 0x00004000

Saved = tuple[Path | None, dict[str, Any]]


class IdOfLinkPP(PostProcessor):
    """Gives the video its id before yt-dlp names the file by it."""

    def __init__(self, link: str) -> None:
        super().__init__()
        self.link = link

    def run(self, information: Any) -> tuple[list[str], Any]:
        extractor = information.get("extractor_key")
        named = ids.id_of(information["id"], extractor, self.link)
        return [], information | {"id": named}


class EndlessPP(PostProcessor):
    """Skips a source with no known end before yt-dlp asks for its first byte, unless
    the request is endless."""

    skipped = False

    def __init__(self, ydl: Any) -> None:
        super().__init__()
        self.ydl = ydl

    def run(self, information: Any) -> tuple[list[str], Any]:
        ydl, live = self.ydl, information.get("is_live")
        ends = ydl.params.get("endless") or (information.get("duration") and not live)
        if not (ends or live) and information["protocol"] in ("http", "https"):
            headers = {"Accept-Encoding": "identity"} | information["http_headers"]
            with ydl.urlopen(Request(information["url"], headers=headers)) as answer:
                ends = "Content-Length" in answer.headers
        self.skipped = ydl.params["skip_download"] = not ends
        return [], information


def _refused(error: Exception) -> bool:
    return failures.kind(error) == "bot"


def _ask(url: str, chosen: dict[str, Any], **more: object) -> Saved:
    ydl = client.YoutubeDL(cast(Any, chosen | more))
    ydl.add_post_processor(IdOfLinkPP(url), when="pre_process")
    end = EndlessPP(ydl)
    ydl.add_post_processor(end, when="before_dl")
    info: Any = ydl.extract_info(url, download=True)
    if info.get("entries"):
        info = info["entries"][0]
    file = None if end.skipped else Path(ydl.prepare_filename(info))
    if file is not None and not file.exists():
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
    return file, kept | {"channel": client.channel_of(kept["id"]) if file else None}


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
    endless: bool = False,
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
        "hls_use_mpegts": False,
        "external_downloader_args": {"ffmpeg_o": ["-vn"]},
        "endless": endless,
    }
    if temporary:
        chosen["nopart"] = True
    file, kept = _save(url, chosen, temporary)
    if file is None:
        return {"endless": True}
    channel = kept["channel"] or kept["uploader"]
    return {
        "file": file.name,
        "hit": client.hit(kept["id"], kept["title"], kept["duration"], channel),
    }

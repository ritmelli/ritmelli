import ctypes
import sys
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any, cast

from ritmelli.sources.youtube import address, attested, client, failures, ids

BELOW_NORMAL_PRIORITY_CLASS = 0x00004000

Saved = tuple[Path, dict[str, Any]]


def _refused(error: Exception) -> bool:
    return failures.kind(error) == "bot"


def _ask(url: str, chosen: dict[str, Any], **more: object) -> Saved:
    ydl = client.YoutubeDL(cast(Any, chosen | more))
    info: Any = ydl.extract_info(url, download=True)
    if info.get("entries"):
        info = info["entries"][0]
    return Path(ydl.prepare_filename(info)), client.trimmed(info)


def _ask_again(url: str, chosen: dict[str, Any], refusal: Exception) -> Saved:
    try:
        fast = address.stream_options(True)["extractor_args"]
    except Exception:
        raise refusal from None
    try:
        file, kept = _ask(url, chosen, extractor_args=fast)
    except Exception as error:
        if _refused(error):
            [visitor] = fast["youtube"]["visitor_data"]
            attested.forget(visitor)
        raise
    return file, kept | {"channel": client.channel_of(kept["id"])}


def _save(url: str, chosen: dict[str, Any], temporary: bool) -> Saved:
    try:
        return _ask(url, chosen)
    except Exception as error:
        if temporary or not _refused(error):
            raise
        return _ask_again(url, chosen, error)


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
        "noprogress": True,
        "format": "bestaudio/best",
        "outtmpl": str(folder / "%(id)s.%(ext)s"),
        "progress_hooks": [hook],
    }
    if temporary:
        chosen["nopart"] = True
    file, kept = _save(url, chosen, temporary)
    if not file.exists():
        raise RuntimeError("the download finished without an audio file")
    channel = kept["channel"] or kept["uploader"]
    return {
        "file": file.name,
        "hit": client.hit(kept["id"], kept["title"], kept["duration"], channel),
    }

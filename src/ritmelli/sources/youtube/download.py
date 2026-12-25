import ctypes
import sys
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any, cast

from ritmelli.sources.youtube import address, attested, client, ids

BELOW_NORMAL_PRIORITY_CLASS = 0x00004000


def _refused(error: Exception) -> bool:
    return "not a bot" in str(error)


def _ask(url: str, chosen: dict[str, Any], **more: object) -> tuple[Any, Any]:
    ydl = client.YoutubeDL(cast(Any, chosen | more))
    return ydl, ydl.extract_info(url, download=True)


def _ask_again(url: str, chosen: dict[str, Any], refusal: Exception) -> tuple[Any, Any]:
    try:
        fast = address.stream_options(True)["extractor_args"]
    except Exception:
        raise refusal from None
    try:
        return _ask(url, chosen, extractor_args=fast)
    except Exception as error:
        if _refused(error):
            [visitor] = fast["youtube"]["visitor_data"]
            attested.forget(visitor)
        raise


def _save(url: str, chosen: dict[str, Any], temporary: bool) -> tuple[Any, Any]:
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
    ydl, info = _save(url, chosen, temporary)
    if info.get("entries"):
        info = info["entries"][0]
    file = Path(ydl.prepare_filename(info))
    if not file.exists():
        raise RuntimeError("the download finished without an audio file")
    kept = client.trimmed(info)
    channel = kept["channel"] or kept["uploader"]
    return {
        "file": file.name,
        "hit": client.hit(kept["id"], kept["title"], kept["duration"], channel),
    }

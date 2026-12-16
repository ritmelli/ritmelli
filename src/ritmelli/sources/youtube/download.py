import ctypes
import sys
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any, cast

from ritmelli.sources.youtube import client, ids

BELOW_NORMAL_PRIORITY_CLASS = 0x00004000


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
    ydl = client.YoutubeDL(cast(Any, chosen))
    info: Any = ydl.extract_info(url, download=True)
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

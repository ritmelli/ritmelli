"""Throwaway: the source of the proof. It sleeps as long as the card says, asks nothing
of the network, and writes when each request began and ended."""

import json
import os
import time
import wave
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

SLEEPS = {"resolve": 14, "search": 24, "download": 90}
RATE = 8000
SECONDS = 180


def _sound(file: Path) -> Path:
    with wave.open(str(file), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(RATE)
        out.writeframes(bytes(2 * RATE * SECONDS))
    return file


def _hit(video: str) -> dict[str, Any]:
    ref = f"youtube:{video}"
    return {
        "ref": ref,
        "title": "one",
        "duration": float(SECONDS),
        "channel": "two",
        "thumb": None,
    }


def _resolved(request: Mapping[str, Any]) -> object:
    given = _hit(video := request["target"])
    del given["ref"]
    stream = _sound(Path(os.environ["PROOF_SOURCE"]) / f"{video}-stream.wav")
    return {**given, "stream": str(stream), "id": video}


def _downloaded(request: Mapping[str, Any]) -> object:
    video = request["target"]
    file = _sound(Path(request["folder"]) / f"{video}.wav")
    return {"file": file.name, "hit": _hit(video)}


GIVES: dict[str, Callable[[Mapping[str, Any]], object]] = {
    "resolve": _resolved,
    "search": lambda _: [_hit("bbbbbbbbbbb")],
    "download": _downloaded,
    "songs": lambda _: [],
    "similar": lambda _: [],
    "album_track": lambda _: None,
    "channel": lambda _: None,
    "warm": lambda _: None,
}


def _told(op: str, what: str) -> None:
    file = Path(os.environ["PROOF_SOURCE"]) / f"{os.getpid()}.jsonl"
    line = {"op": op, "what": what, "at": time.time(), "pid": os.getpid()}
    with file.open("a", encoding="utf-8") as out:
        out.write(json.dumps(line) + "\n")


def _asked(op: str) -> Callable[[Mapping[str, Any], Callable[[float], None]], object]:
    def answer(request: Mapping[str, Any], _: Callable[[float], None]) -> object:
        _told(op, "began")
        time.sleep(SLEEPS.get(op, 0))
        given = GIVES[op](request)
        _told(op, "ended")
        return given

    return answer


ANSWERS = {op: _asked(op) for op in GIVES}

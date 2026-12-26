"""Throwaway: a source that sleeps, asks nothing of the network, and writes how long each request took."""

import json
import os
import time
import wave
from functools import partial
from pathlib import Path

SLEEPS = {"resolve": 14, "search": 24, "download": 90}
OTHERS = {"songs": [], "similar": [], "album_track": None, "channel": None, "warm": None}


def _hit(video):
    return {"ref": f"youtube:{video}", "title": "one", "duration": 180.0, "channel": "two", "thumb": None}


def _silence(file):
    with wave.open(str(file), "wb") as out:
        out.setparams((1, 2, 8000, 0, "NONE", ""))
        out.writeframes(bytes(2 * 8000 * 180))
    return file


def _given(op, request):
    match op:
        case "search":
            return [_hit("bbbbbbbbbbb")]
        case "resolve":
            hit = _hit(video := request["target"])
            stream = _silence(Path(os.environ["PROOF_SOURCE"]) / f"{video}.wav")
            return {"id": video, "stream": str(stream)} | {key: hit[key] for key in hit if key != "ref"}
        case "download":
            video = request["target"]
            return {"file": _silence(Path(request["folder"]) / f"{video}.wav").name, "hit": _hit(video)}
        case _:
            return OTHERS[op]


def _answer(op, request, _):
    began = time.time()
    time.sleep(SLEEPS.get(op, 0))
    given = _given(op, request)
    with (Path(os.environ["PROOF_SOURCE"]) / f"{os.getpid()}.jsonl").open("a", encoding="utf-8") as out:
        out.write(json.dumps({"op": op, "at": began, "took": round(time.time() - began, 1)}) + "\n")
    return given


ANSWERS = {op: partial(_answer, op) for op in (*SLEEPS, *OTHERS)}

import json, os, sys, tempfile, time
from pathlib import Path

sys.path.insert(0, "tools/proof")
import prove

folder = tempfile.TemporaryDirectory()
app = [sys.executable, "-m", "ritmelli.app", "--mock", "--data", folder.name]


def values():
    [path] = Path(folder.name).rglob("settings.json")
    return path, json.loads(path.read_text("utf-8"))["values"]


def edit(added):
    path, now = values()
    path.with_suffix(".new").write_text(json.dumps({"version": 1, "values": now | added}), "utf-8")
    os.replace(path.with_suffix(".new"), path)


def volume(level):
    print("volume", level, "answers", prove._sent(ports, "pc", "volume", {"level": level})[0])


def expect(want):
    print("state", json.dumps(want), prove._state(ports["pc"], want) or "ok")


def file():
    time.sleep(0.5)
    print("file", json.dumps(values()[1], sort_keys=True))


with prove._running(app, [], "first run") as (_, ports):
    volume(0.3)
    time.sleep(0.5)
    edit({"mix.auto_level": False, "mix.later": 1, "mix.volume": 0.9})
    volume(0.5)
    file()
    expect({"mix.volume": 0.5, "mix.auto_level": True})
with prove._running(app, [], "second run") as (_, ports):
    expect({"mix.volume": 0.5, "mix.auto_level": False})
folder.cleanup()

"""Item 6: the voice changer, with a process that ends as it starts, or with one that only
sleeps, as an exe that stays behind its window. The ring has a name no app uses."""

import json
import os
import sys
import tempfile
import time
from pathlib import Path
from queue import Empty, SimpleQueue

from ritmelli.features.voice.on_voice_changer_failed import voice_changer_failed
from ritmelli.features.voice.state import Pedal, VoiceState
from ritmelli.kernel import State
from ritmelli.ports.voice_changer import run
from ritmelli.ports.voice_changer.effects import StartVoiceChanger, VoiceChangerFailed

TEXT = "The voice changer closed unexpectedly. Your voice goes to the game with no effect."
LAYOUT = Path(__file__).parents[1] / "filter/abi/ring.layout.json"
sleeps = sys.argv[1] == "sleeps"
wrong = []


def check(holds, what):
    print(f"  {'ok   ' if holds else 'WRONG'} {what}", flush=True)
    if not holds:
        wrong.append(what)


if sleeps:
    run.argv = lambda _: [sys.executable, "-c", "import time; time.sleep(600)"]
print(f"  -- the process of the voice changer {sys.argv[1]}")
folder = Path(tempfile.mkdtemp())
layout = json.loads(LAYOUT.read_text("utf-8"))
layout["map"] = f"Global\\ProofOfAnotherRing{os.getpid()}"
(folder / "layout.json").write_text(json.dumps(layout), "utf-8")
run.prepare(folder, {"deep": folder}, folder / "layout.json")
events = SimpleQueue()
began = time.monotonic()
run.start_voice_changer(StartVoiceChanger("deep", None), lambda event: events.put((time.monotonic() - began, event)))
child = run.voice_changers[-1][0]
try:
    seconds, event = events.get(timeout=40)
except Empty:
    seconds, event = time.monotonic() - began, None
print(f"  | after {seconds:.1f} s: {event}; the exit code of the process is {child.wait(0)}")
if sleeps:
    check(event is None and child.wait(0) is None, "no event comes in 40 s, while the process sleeps")
    run.stop()
    check(child.wait(5) is not None, "the process that slept is gone")
else:
    check(isinstance(event, VoiceChangerFailed) and event.reason == "ended" and seconds < 5, "VoiceChangerFailed comes at once, with the reason ended")
    check(child.wait(5) == 70, "the process ended with 70")
    pedal = Pedal(("deep",), "listening", 0.5)
    before = VoiceState(effect="voice-changer", pedal=pedal)
    after = voice_changer_failed(State().put(before), event).state[VoiceState]
    print(f"  | effect {before.effect} -> {after.effect}, pedal {after.pedal}")
    check(after.effect == "none", "voice_changer_failed turns the effect to none")
    check(after.pedal.error.text == TEXT and after.pedal.step is None, "the pedal says that the voice changer closed unexpectedly")
time.sleep(1)
sys.exit(bool(wrong))

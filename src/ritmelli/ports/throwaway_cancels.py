import json
import queue
import sys
import tempfile
import threading
import time
import wave
from pathlib import Path

import numpy as np

from ritmelli.diagnostics.journal import journal
from ritmelli.ports.ffmpeg import run

TIMES = 50
spawn, opened = run.spawn_below_normal_with_stderr, []


def counted(argv, timeout):
    opened.append(spawn(argv, timeout))
    return opened[-1]


def told(logs):
    lines = (logs / "diagnostics.jsonl").read_text().splitlines()
    ends = [each for each in map(json.loads, lines) if each["kind"] == "child"]
    text = f"{len(opened)} opened ffmpeg, {len(ends)} records"
    opened.clear()
    return f"{text} {ends[-1]['numbers']}" if ends else text


run.spawn_below_normal_with_stderr = counted
with tempfile.TemporaryDirectory() as made:
    folder = Path(made)
    gone, long = str(folder / "gone.wav"), str(folder / "long.wav")
    with wave.open(long, "wb") as file:
        file.setparams((1, 2, 8000, 0, "NONE", ""))
        tone = np.sin(np.arange(8000) * 2 * np.pi * 440 / 8000) * 8000
        file.writeframes(tone.astype("<i2").tobytes() * 1800)
    loudness = run.FileLoudness(Path(sys.argv[1]))
    first, second = queue.SimpleQueue(), queue.SimpleQueue()
    with journal(folder / "control", {}):
        loudness.measure(gone, first.put)
        first.get(timeout=30)
    print("not cancelled:", told(folder / "control"))
    lufs, go = loudness._lufs, threading.Event()
    loudness._lufs = lambda *args: go.wait() and lufs(*args)
    with journal(folder / "before", {}):
        for _ in range(TIMES):
            loudness.measure(gone, first.put)()
        go.set()
        none = [first.get(timeout=30) for _ in range(TIMES)].count(None)
    print(f"{TIMES} cancelled before they start: {none} None,", told(folder / "before"))
    with journal(folder / "both", {}):
        cancel = loudness.measure(long, first.put)
        loudness.measure(long, second.put)
        while len(opened) < 2:
            time.sleep(0.001)
        cancel()
        both = first.get(timeout=60), second.get(timeout=60)
    print("two of one file, the first cancelled:", *both, told(folder / "both"))

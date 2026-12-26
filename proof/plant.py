"""The plants of the throwaway build, over the code of the head. Each one waits for a
variable of the environment, so with none the app does what the head does."""

from pathlib import Path


def plant(path: str, *swaps: tuple[str, str]) -> None:
    file = Path(path)
    text = file.read_text("utf-8")
    for old, new in swaps:
        assert text.count(old) == 1, (path, old, text.count(old))
        text = text.replace(old, new)
    file.write_text(text, "utf-8", newline="\n")


plant(
    "src/ritmelli/audio/ring.py",
    ("import math\n", "import math\nimport os\n"),
    ("import sys\nimport time\n", "import sys\nimport threading\nimport time\n"),
    (
        "class Lap:\n",
        'PLANT = [float(each) for each in os.environ.get("PROOF_LAP_AT", "").split()]\n'
        "BORN = time.perf_counter()\n"
        "HOLD, FREE = threading.Event(), threading.Event()\n\n\nclass Lap:\n",
    ),
    (
        "    def run(self, now: float) -> None:\n",
        "    def run(self, now: float) -> None:\n"
        "        if PLANT and now - BORN > PLANT[0]:\n"
        "            PLANT.clear()\n"
        "            time.sleep(10)\n"
        "        if HOLD.is_set():\n"
        "            FREE.wait()\n",
    ),
)
plant(
    "src/ritmelli/sources/youtube/source.py",
    ("import importlib\n", "import importlib\nimport os\n"),
    ("import sys\n", "import sys\nimport time\n"),
    (
        "def _search(request: Mapping[str, Any], _: Progress) -> object:\n",
        "def _search(request: Mapping[str, Any], _: Progress) -> object:\n"
        '    if os.environ.get("PROOF_SEARCH"):\n'
        "        time.sleep(15)\n"
        "        return []\n",
    ),
)
plant(
    "src/ritmelli/transports/run.py",
    ("import gc\n", "import gc\nimport json\n"),
    ("import logging\n", "import logging\nimport os\n"),
    ("import threading\n", "import threading\nimport time\n"),
    ("from ritmelli.audio.run import meter\n", "from ritmelli.audio import ring\nfrom ritmelli.audio import run as audio\nfrom ritmelli.audio.run import meter\nfrom ritmelli.diagnostics import calls\n"),
    ("UNKNOWN = 2\n", "UNKNOWN = 2\n" + '''HOLDS = os.environ.get("PROOF_HOLD")
LOOKS: list[float] = []


def told(event: str) -> None:
    """Writes the threads and the frame, on the clock of the journal."""
    if out := os.environ.get("PROOF_OUT"):
        heard = meter()
        said = {
            "event": event,
            "up": time.monotonic() - calls.BEGAN,
            "frame": heard and heard.frame,
            "threads": [each.name for each in threading.enumerate()],
        }
        with open(out, "a", encoding="utf-8") as file:
            file.write(json.dumps(said) + "\\n")


def looked():
    """Only the stall watch asks for the meter by this name."""
    LOOKS.append(time.monotonic())
    return meter()


def hold() -> None:
    ring.HOLD.set()
    time.sleep(0.3)
    told("sound held")


def free() -> None:
    told("sound let go")
    ring.HOLD.clear()
    ring.FREE.set()


def held_before_the_watch() -> None:
    if HOLDS:
        audio.meter = looked
    if HOLDS == "still":
        time.sleep(1)
        hold()
        threading.Timer(8, free).start()
    elif HOLDS:
        threading.Timer(20, hold).start()


def let_go_just_after_a_look() -> None:
    """So that no turn comes between this and the stop, and only the last look is left."""
    if HOLDS == "last":
        seen = len(LOOKS)
        while len(LOOKS) == seen:
            time.sleep(0.005)
        free()
        time.sleep(0.1)
        told(f"looks since: {len(LOOKS) - seen - 1}")


'''),
    (
        "    stop_stall_watch = stall_watch.start()\n",
        '    held_before_the_watch()\n    told("stall watch starts")\n'
        '    off = os.environ.get("PROOF_NO_WATCH")\n'
        "    stop_stall_watch = (lambda: None) if off else stall_watch.start()\n",
    ),
    ("    def close() -> None:\n", '    def close() -> None:\n        told("close begins")\n'),
    (
        "        stop_stall_watch()\n",
        '        let_go_just_after_a_look()\n        told("keeper stopped")\n'
        '        stop_stall_watch()\n        told("watch stopped")\n        ring.FREE.set()\n',
    ),
    ("        children.close()\n", '        children.close()\n        told("closed")\n'),
    ("    with journal(data_folder / \"logs\", built):\n", '    told("before served")\n    with journal(data_folder / "logs", built):\n'),
    (
        "        _shown_until_closed(data_folder, invite)\n    return 0\n",
        '        _shown_until_closed(data_folder, invite)\n    told("main ends")\n    return 0\n',
    ),
)

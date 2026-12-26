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
    (
        "class Lap:\n",
        'PLANT = [float(each) for each in os.environ.get("PROOF_LAP_AT", "").split()]\n'
        "BORN = time.perf_counter()\n\n\nclass Lap:\n",
    ),
    (
        "    def run(self, now: float) -> None:\n",
        "    def run(self, now: float) -> None:\n"
        "        if PLANT and now - BORN > PLANT[0]:\n"
        "            PLANT.clear()\n"
        "            time.sleep(10)\n",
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
    (
        "UNKNOWN = 2\n",
        "UNKNOWN = 2\n\n\n"
        "def told(event: str) -> None:\n"
        '    if out := os.environ.get("PROOF_OUT"):\n'
        "        names = [each.name for each in threading.enumerate()]\n"
        '        said = {"event": event, "at": time.monotonic(), "threads": names}\n'
        '        with open(out, "a", encoding="utf-8") as file:\n'
        '            file.write(json.dumps(said) + "\\n")\n\n\n',
    ),
    (
        "    stop_stall_watch = stall_watch.start()\n",
        '    off = os.environ.get("PROOF_NO_WATCH")\n'
        "    stop_stall_watch = (lambda: None) if off else stall_watch.start()\n",
    ),
    ("    def close() -> None:\n", '    def close() -> None:\n        told("close begins")\n'),
    (
        "        stop_stall_watch()\n",
        '        told("keeper stopped")\n        stop_stall_watch()\n        told("watch stopped")\n',
    ),
    ("        children.close()\n", '        children.close()\n        told("closed")\n'),
    (
        "        _shown_until_closed(data_folder)\n    return 0\n",
        '        _shown_until_closed(data_folder)\n    told("main ends")\n    return 0\n',
    ),
    ("    running = served(PORT)\n", '    told("before served")\n    running = served(PORT)\n'),
)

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
        "from collections.abc import Awaitable, Callable, Sequence\n",
        "from collections.abc import Awaitable, Callable, Sequence\n"
        "from itertools import repeat\n",
    ),
    (
        "UNKNOWN = 2\n",
        "UNKNOWN = 2\n\n\n"
        "def planted_sum(count: int, took: list[float]) -> None:\n"
        "    began, worked = time.perf_counter(), time.process_time()\n"
        "    sum(repeat(0, count))\n"
        "    took += time.perf_counter() - began, time.process_time() - worked\n"
        "    time.sleep(0.2)\n\n\n"
        "def planted(armed: str, seconds: float) -> None:\n"
        '    """Holds the interpreter once, in one call in C, when the file comes."""\n'
        "    while not os.path.exists(armed):\n"
        "        time.sleep(0.05)\n"
        "    rounds: list[float] = []\n"
        "    for _ in range(4):\n"
        "        began = time.perf_counter()\n"
        "        sum(repeat(0, 150_000_000))\n"
        "        rounds.append(time.perf_counter() - began)\n"
        "        time.sleep(0.3)\n"
        "    count = int(150_000_000 * seconds * 1.02 / min(rounds))\n"
        "    time.sleep(2)\n"
        "    took: list[float] = []\n"
        "    planted_sum(count, took)\n"
        '    said = {"held": took[0], "worked": took[1], "count": count}\n'
        '    Path(armed + ".ran").write_text(json.dumps(said), "utf-8")\n\n\n'
        "def told(event: str) -> None:\n"
        '    if out := os.environ.get("PROOF_OUT"):\n'
        "        names = [each.name for each in threading.enumerate()]\n"
        '        said = {"event": event, "at": time.perf_counter(), "threads": names}\n'
        '        with open(out, "a", encoding="utf-8") as file:\n'
        '            file.write(json.dumps(said) + "\\n")\n\n\n',
    ),
    (
        "    stop_stall_watch = stall_watch.start()\n",
        '    off = os.environ.get("PROOF_NO_WATCH")\n'
        "    stop_stall_watch = (lambda: None) if off else stall_watch.start()\n"
        '    if armed := os.environ.get("PROOF_HOLD"):\n'
        '        ask = armed, float(os.environ["PROOF_HOLD_S"])\n'
        '        name = "the-plant"\n'
        "        threading.Thread(target=planted, args=ask, name=name, daemon=True).start()\n",
    ),
    ("    def close() -> None:\n", '    def close() -> None:\n        told("close begins")\n'),
    (
        "        stop_stall_watch()\n",
        '        told("keeper stopped")\n        stop_stall_watch()\n        told("watch stopped")\n',
    ),
    ("        children.close()\n", '        children.close()\n        told("closed")\n'),
    (
        "        _shown_until_closed(data_folder, invite)\n    return 0\n",
        '        _shown_until_closed(data_folder, invite)\n    told("main ends")\n    return 0\n',
    ),
    ("    running = served(PORT, invite)\n", '    told("before served")\n    running = served(PORT, invite)\n'),
)

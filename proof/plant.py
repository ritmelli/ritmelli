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
    "src/ritmelli/ports/window/run.py",
    ("import ctypes\n", "import ctypes\nimport json\nimport os\n"),
    ("import webbrowser\n", "import threading\nimport time\nimport webbrowser\n"),
    (
        "def _listed(window: webview.Window, /) -> None:\n",
        "def activated(_sender: object, _args: object) -> None:\n"
        '    """Holds the thread of the window once, in the activation that finds the file."""\n'
        '    armed = os.environ.get("PROOF_WINDOW")\n'
        "    if armed and os.path.exists(armed):\n"
        "        os.remove(armed)\n"
        "        began = time.monotonic()\n"
        "        time.sleep(30)\n"
        '        said = {"thread": threading.get_native_id(), "listed": len(handle_threads)}\n'
        '        said["held"] = time.monotonic() - began\n'
        '        Path(armed + ".ran").write_text(json.dumps(said), "utf-8")\n\n\n'
        "def _listed(window: webview.Window, /) -> None:\n",
    ),
    (
        "        own.append((window.native.Handle.ToInt64(), get_ident()))\n",
        "        own.append((window.native.Handle.ToInt64(), get_ident()))\n"
        "        window.native.Activated += activated\n",
    ),
)
plant(
    "src/ritmelli/transports/http_local.py",
    ("import json\n", "import json\nimport os\n"),
    ("import secrets\n", "import secrets\nimport time\n"),
    (
        "    async def served(_: web.Request) -> web.Response:\n",
        "    async def served(request: web.Request) -> web.Response:\n"
        '        if os.environ.get("PROOF_REQUEST") and "hold" in request.query:\n'
        "            time.sleep(30)\n",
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
        '        said = {"event": event, "at": time.perf_counter(), "threads": names}\n'
        '        with open(out, "a", encoding="utf-8") as file:\n'
        '            file.write(json.dumps(said) + "\\n")\n\n\n',
    ),
    (
        "    stop_stall_watch = stall_watch.start(loop)\n",
        '    off = os.environ.get("PROOF_NO_WATCH")\n'
        "    stop_stall_watch = (lambda: None) if off else stall_watch.start(loop)\n",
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
    (
        "    running = served(PORT, invite)\n",
        '    told("before served")\n    running = served(PORT, invite)\n',
    ),
)

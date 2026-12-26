"""Plants for the proof, in the files of the tree it runs in. plant.py <name>...  Each text must be there once."""

import sys
from pathlib import Path

RUN = "src/ritmelli/transports/run.py"
PHONE = "src/ritmelli/transports/phone.py"
WINDOW = "src/ritmelli/ports/window/run.py"
UNCAUGHT = "src/ritmelli/diagnostics/uncaught.py"
MAIN = "def main(args: Sequence[str]) -> int:\n"
BREAKS = 'raise ZeroDivisionError("Nome Secreto")\n'
PLANTS = {
    "to-stderr": (RUN, MAIN, f"{MAIN}    __import__('ritmelli.diagnostics').diagnostics.to_stderr()\n"),
    "role-of": (
        PHONE,
        '        if request.remote != "127.0.0.1":\n',
        f'        if request.path == "/api/planted":\n            {BREAKS}        if request.remote != "127.0.0.1":\n',
    ),
    "shown": (
        WINDOW,
        "    window.events.shown += lambda: windows.append(window)\n",
        "    def planted_shown() -> None:\n"
        '        if __import__("os").environ.get("PROOF_PLANT") == "shown":\n'
        f"            {BREAKS}\n"
        "    window.events.shown += planted_shown\n"
        "    window.events.shown += lambda: windows.append(window)\n",
    ),
    "started": (
        WINDOW,
        "    def started(_sender: object, _done: object, /) -> None:\n",
        "    def started(_sender: object, _done: object, /) -> None:\n"
        '        if __import__("os").environ.get("PROOF_PLANT") == "started":\n'
        f"            {BREAKS}",
    ),
    "no-excepthook": (UNCAUGHT, "        on_handed(kind, error, trace)\n", ""),
    "no-thread-hook": (UNCAUGHT, "        on_ended(end)\n", ""),
    "no-unraisable-hook": (UNCAUGHT, "        on_ignored(lost)\n", ""),
    "no-last-resort": (
        UNCAUGHT,
        "        if hearing == [self] and logging.lastResort:\n            logging.lastResort.handle(record)\n",
        "",
    ),
    "main-not-listening": (RUN, "@uncaught.heard()\n", ""),
    "no-other-side": (
        "src/ritmelli/diagnostics/calls.py",
        " or by_the_other_side(error)\n",
        "\n",
    ),
}

if __name__ == "__main__":
    for name in sys.argv[1:]:
        file, before, after = PLANTS[name]
        path = Path(file)
        text = path.read_text("utf-8")
        if text.count(before) != 1:
            sys.exit(f"{name}: found {text.count(before)} times in {file}")
        path.write_text(text.replace(before, after), "utf-8", newline="\n")
        print(f"planted {name} in {file}")

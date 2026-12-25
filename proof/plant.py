"""Item 8: puts one plant in the code. Undo it with git checkout. plant.py <name>"""

import sys
from pathlib import Path

CODE = Path("src/ritmelli/transports/run_log.py")
HOME = Path("src/ritmelli/transports/run.py")
QUEUED = 'self._lines.put(f"{now} {line}{os.linesep}")'
PLANTS = {
    "no-offset": [("datetime.now().astimezone()", "datetime.now()")],
    "no-close": [
        ("    def _turned(self) -> io.FileIO:\n        self.close()\n",
         "    def _turned(self) -> io.FileIO:\n"),
    ],
    "direct": [
        ('        self._lines.put("")\n', "        self._direct = Capped(path)\n"),
        (QUEUED,
         'self._direct.append(f"{now} {line}{os.linesep}".encode())'),
    ],
    "refusal-through": [
        ("        with suppress(OSError):\n            self._path.replace(aside)\n",
         "        self._path.exists() and self._path.replace(aside)\n"),
    ],
    "refusal-to-the-thread": [
        ("        with suppress(OSError):\n            self._path.replace(aside)\n",
         "        self._path.exists() and self._path.replace(aside)\n"),
        ("                with suppress(OSError):\n                    file.append(",
         "                if True:\n                    file.append("),
    ],
    "no-atexit": [("        atexit.register(dated.close)\n", "")],
    "no-import": [("import logging\n", "")],
    "each-failure": [("            if not broke:\n", "            if True:\n")],
}
code = HOME if sys.argv[1] in ("no-import", "each-failure") else CODE
text = code.read_text("utf-8")
for old, new in PLANTS[sys.argv[1]]:
    if text.count(old) != 1:
        sys.exit(f"{sys.argv[1]}: {old!r} is there {text.count(old)} times, not once")
    text = text.replace(old, new)
code.write_text(text, "utf-8", newline="\n")

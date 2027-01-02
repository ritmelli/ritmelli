import re
import subprocess
import sys
from pathlib import Path

FOLDER = Path("src/ritmelli/ports/win_volume")
RUN = FOLDER / "run.py"
TESTS = [FOLDER / name for name in ("mic_mute_test.py", "mic_mute_notifications_test.py")]
OUT = """        _unless_windows_fails(
            lambda: endpoint.UnregisterControlChangeNotify(self._notifications)
        )
"""
GONE = "        endpoint.Release()\n"
EMPTY = "        c_void_p.from_buffer(endpoint).value = None\n"
EXIT = "        if sys.is_finalizing():\n            return\n"
ENDED = "        self._thread, endpoint = None, self._endpoint\n"
UNLESS_IT_EXITS = """        if not sys.is_finalizing():
            _unless_windows_fails(
                lambda: endpoint.UnregisterControlChangeNotify(self._notifications)
            )
"""
KEPT = "self._muted = [now, *told][-1]"
BEGAN = "any(b and not a for a, b in pairwise([self._muted, *told]))"
CUTS = [
    ("no notification is queued", "self.states.append(notification[0].muted)", "pass"),
    ("only the last notification is queued", "self.states = deque[int]()", "self.states = deque[int](maxlen=1)"),
    ("the listener is never registered", "        endpoint.RegisterControlChangeNotify(self._notifications)\n", ""),
    ("the read tells the state alone", "return now or began", "return now"),
    ("the read says muted before it keeps what it saw", "        waiting = self", "        if now:\n            return True\n        waiting = self"),
    ("a notification of the volume counts as a mute", BEGAN, "any(told)"),
    ("no mute counts after a read that saw one", BEGAN, "any(told) and not self._muted"),
    ("the last notification is forgotten", KEPT, "self._muted = now"),
    ("the first notification is kept, not the last", KEPT, "self._muted = [now, *told][:2][-1]"),
    ("the sample is forgotten", KEPT, "self._muted = [self._muted, *told][-1]"),
    ("a mute in the sample hides that it ended", KEPT, "self._muted = now or [now, *told][-1]"),
    ("a failed read throws the notifications away", "            return None\n        waiting", "            return self._notifications.states.clear()\n        waiting"),
    ("an old read, or one of another thread, asks Windows", "        if self._thread != get_ident():\n            return None\n", ""),
    ("the end of a thread ends nothing", "        self.listening.end()", "        pass"),
    ("the read holds what ends with the thread", "    return listening.read\n", "    held = _here.held\n    return lambda: held.listening.read()\n"),
    ("a lookup does not end the one before", "        _here.held = None\n", ""),
    ("the listener stays registered", OUT, ""),
    ("the error of taking it out comes out", OUT, "        endpoint.UnregisterControlChangeNotify(self._notifications)\n"),
    ("the pointer goes before the listener", OUT + GONE + EMPTY, GONE + EMPTY + OUT),
    ("the pointer is left to its last holder", GONE + EMPTY, ""),
    ("the exit of Python ends it", EXIT, ""),
    ("the exit of Python ends that of the main thread", "if sys.is_finalizing():", "if self._thread != get_ident():"),
    ("the exit of Python still releases the pointer", EXIT + ENDED + OUT, ENDED + UNLESS_IT_EXITS),
    ("another id for the listener", "{657804FA-", "{657804FB-"),
    ("the mute is read 4 bytes later", '("context", GUID), ("muted"', '("context", GUID), ("skipped", c_int), ("muted"'),
]


def scenarios() -> tuple[int, str]:
    command = [sys.executable, "-m", "pytest", "-q", "--timeout=20", "--tb=line", "-p", "no:cacheprovider", *TESTS]
    try:
        done = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, timeout=90)
    except subprocess.TimeoutExpired:
        return 1, "ran past 90 s"
    text = done.stdout.decode("utf-8", "replace")
    failed = re.findall(r"^FAILED \S+::test_(\w+)", text, re.M)
    return done.returncode, ", ".join(failed) or (text.strip().splitlines() or ["no output"])[-1]


def main() -> int:
    source, passed = RUN.read_bytes(), 0
    print("no cut:", scenarios())
    try:
        for name, old, new in CUTS:
            text = source.decode()
            assert text.count(old) == 1, name
            RUN.write_bytes(text.replace(old, new).encode())
            code, seen = scenarios()
            passed += code == 0
            print(f"[{'PASSED' if code == 0 else 'fell'}] {name}: {seen}", flush=True)
    finally:
        RUN.write_bytes(source)
    code, seen = scenarios()
    print(f"put back: {(code, seen)}; {len(CUTS)} cuts, {passed} that no scenario noticed")
    return int(bool(passed or code))


if __name__ == "__main__":
    sys.exit(main())

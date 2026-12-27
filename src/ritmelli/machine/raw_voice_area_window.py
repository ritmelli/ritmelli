"""A window with a person at its keys: a pseudoconsole on Windows, and a pty for the
rehearsal. Its argument is a JSON file with the program to run and the steps: wait for a
file or for a text, wait, type a line, press Ctrl+C some times, hold it, and wait for
the end. A key goes in as the character 3, which the console turns into the press of
Ctrl+C, so the mode of the console decides what becomes of it. It prints each step, the
exit code and what the window showed."""

import ctypes
import json
import os
import re
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from ctypes import (
    POINTER,
    Structure,
    byref,
    c_int16,
    c_int32,
    c_size_t,
    c_uint16,
    c_uint32,
    c_void_p,
    c_wchar_p,
    create_string_buffer,
    create_unicode_buffer,
    sizeof,
)
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

COLUMNS, ROWS = 240, 200


class Size(Structure):
    _fields_ = [("x", c_int16), ("y", c_int16)]


class Startup(Structure):
    _fields_ = [
        ("size", c_uint32),
        ("reserved", c_void_p),
        ("desktop", c_void_p),
        ("title", c_void_p),
        ("place", c_uint32 * 7),
        ("flags", c_uint32),
        ("show", c_uint16),
        ("more", c_uint16),
        ("rest", c_void_p),
        ("handles", c_void_p * 3),
        ("attributes", c_void_p),
    ]


class Process(Structure):
    _fields_ = [
        ("process", c_void_p),
        ("thread", c_void_p),
        ("pid", c_uint32),
        ("tid", c_uint32),
    ]


assert (sizeof(Size), sizeof(Startup), sizeof(Process)) == (4, 112, 24)


class WindowsWindow:
    def __init__(self, argv: list[str]) -> None:
        import msvcrt

        windows: Any = ctypes
        files: Any = msvcrt
        self.last_error: Callable[[], int] = windows.get_last_error
        k: Any = windows.WinDLL("kernel32", use_last_error=True)
        self.k = k
        for name, takes in {
            "CreatePipe": [c_void_p, c_void_p, c_void_p, c_uint32],
            "CreatePseudoConsole": [Size, c_void_p, c_void_p, c_uint32, c_void_p],
            "ClosePseudoConsole": [c_void_p],
            "CloseHandle": [c_void_p],
            "InitializeProcThreadAttributeList": [
                c_void_p,
                c_uint32,
                c_uint32,
                POINTER(c_size_t),
            ],
            "UpdateProcThreadAttribute": [
                c_void_p,
                c_uint32,
                c_size_t,
                c_void_p,
                c_size_t,
                c_void_p,
                c_void_p,
            ],
            "CreateProcessW": [
                c_wchar_p,
                c_void_p,
                c_void_p,
                c_void_p,
                c_int32,
                c_uint32,
                c_void_p,
                c_wchar_p,
                c_void_p,
                c_void_p,
            ],
            "WaitForSingleObject": [c_void_p, c_uint32],
            "GetExitCodeProcess": [c_void_p, c_void_p],
            "SetConsoleCtrlHandler": [c_void_p, c_int32],
        }.items():
            getattr(k, name).argtypes = takes
        k.WaitForSingleObject.restype = c_uint32
        k.ClosePseudoConsole.restype = None
        keys, typed, screen, shown = (c_void_p() for _ in range(4))
        self.must(k.CreatePipe(byref(keys), byref(typed), None, 0), "CreatePipe")
        self.must(k.CreatePipe(byref(screen), byref(shown), None, 0), "CreatePipe")
        self.console = c_void_p()
        size = Size(COLUMNS, ROWS)
        result = k.CreatePseudoConsole(size, keys, shown, 0, byref(self.console))
        self.must(result == 0, f"CreatePseudoConsole ({result & 0xFFFFFFFF:#x})")
        k.CloseHandle(keys)
        k.CloseHandle(shown)
        needed = c_size_t()
        k.InitializeProcThreadAttributeList(None, 1, 0, byref(needed))
        self.room = create_string_buffer(needed.value)
        begun = k.InitializeProcThreadAttributeList(self.room, 1, 0, byref(needed))
        self.must(begun, "InitializeProcThreadAttributeList")
        pseudoconsole = 0x00020016
        given = k.UpdateProcThreadAttribute(
            self.room,
            0,
            pseudoconsole,
            self.console,
            sizeof(c_void_p),
            None,
            None,
        )
        self.must(given, "UpdateProcThreadAttribute")
        its_own_handles, extended = 0x100, 0x00080000
        start = Startup(size=sizeof(Startup), flags=its_own_handles)
        start.attributes = ctypes.addressof(self.room)
        self.child = Process()
        k.SetConsoleCtrlHandler(None, 0)
        line = create_unicode_buffer(subprocess.list2cmdline(argv))
        made = k.CreateProcessW(
            None,
            line,
            None,
            None,
            0,
            extended,
            None,
            None,
            byref(start),
            byref(self.child),
        )
        self.must(made, "CreateProcessW")
        self.pid: int = self.child.pid
        self.keys: int = files.open_osfhandle(typed.value or 0, 0)
        self.screen: int = files.open_osfhandle(screen.value or 0, os.O_RDONLY)

    def must(self, ok: object, name: str) -> None:
        if not ok:
            raise OSError(f"{name} failed: {self.last_error()}")

    def code(self) -> int | None:
        if self.k.WaitForSingleObject(self.child.process, 0) != 0:
            return None
        code = c_uint32()
        self.k.GetExitCodeProcess(self.child.process, byref(code))
        return code.value

    def kill(self) -> None:
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(self.pid)], check=False)

    def close(self) -> None:
        self.k.ClosePseudoConsole(self.console)


class PtyWindow:
    def __init__(self, argv: list[str]) -> None:
        import fcntl
        import pty
        import struct
        import termios

        self.pid, self.keys = pty.fork()
        if self.pid == 0:
            os.environ["TERM"] = "dumb"
            os.execvp(argv[0], argv)
        self.screen = self.keys
        self.ended: int | None = None
        size = struct.pack("HHHH", ROWS, COLUMNS, 0, 0)
        fcntl.ioctl(self.keys, termios.TIOCSWINSZ, size)

    def code(self) -> int | None:
        if self.ended is None:
            pid, status = os.waitpid(self.pid, os.WNOHANG)
            if pid:
                self.ended = os.waitstatus_to_exitcode(status)
        return self.ended

    def kill(self) -> None:
        os.kill(self.pid, 9)

    def close(self) -> None:
        pass


shown = bytearray()
starts: list[tuple[str, int]] = [("", 0)]


def read(window: "WindowsWindow | PtyWindow") -> None:
    answers = {b"\x1b[6n": b"\x1b[1;1R", b"\x1b[c": b"\x1b[?61c"}
    while True:
        try:
            got = os.read(window.screen, 65536)
        except OSError:
            return
        if not got:
            return
        shown.extend(got)
        for question, answer in answers.items():
            for _ in range(got.count(question)):
                os.write(window.keys, answer)


def plain(start: int, end: int | None = None) -> str:
    text = bytes(shown[start:end]).decode("utf-8", "replace")
    text = re.sub(r"\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)", "", text)
    text = re.sub(r"\x1b\[(\d*)C", lambda m: " " * int(m[1] or 1), text)
    text = re.sub(r"\x1b\[[\d;]*H", "\n", text)
    text = re.sub(r"\x1b(?:\[[0-?]*[ -/]*[@-~]|[@-Z\\-_=>])", "", text)
    return text.replace("\r", "")


def until(done: Callable[[], bool], seconds: float) -> bool:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if done():
            return True
        time.sleep(0.05)
    return False


def clock() -> str:
    return datetime.now(UTC).strftime("%H:%M:%S.%f")[:-3]


def act(window: "WindowsWindow | PtyWindow", kind: str, *of: Any) -> str | None:
    if kind == "file":
        path, seconds = Path(str(of[0])), float(str(of[1]))
        until(lambda: path.exists() or window.code() is not None, seconds)
        return None if path.exists() else f"no {path.name} in {seconds} s"
    if kind == "text":
        text, seconds = str(of[0]), float(str(of[1]))
        since = starts[-1][1]
        there = until(lambda: text in plain(since).replace("\n", ""), seconds)
        return None if there else f"no '{text}' on the screen in {seconds} s"
    if kind == "sleep":
        time.sleep(float(str(of[0])))
    elif kind == "type":
        starts.append((str(of[0]), len(shown)))
        os.write(window.keys, str(of[0]).encode() + b"\r")
    elif kind == "press":
        for _ in range(int(str(of[0]))):
            os.write(window.keys, b"\x03")
            time.sleep(0.4)
    elif kind == "hold":
        print(f"WINDOW {clock()}: holds Ctrl+C")
        path, end = Path(str(of[0])), time.monotonic() + float(str(of[1]))
        while time.monotonic() < end and not path.exists():
            os.write(window.keys, b"\x03")
            time.sleep(0.03)
    elif kind == "end":
        ended = until(lambda: window.code() is not None, float(str(of[0])))
        return None if ended else f"it still ran after {of[0]} s"
    return None


def main() -> None:
    out: Any = sys.stdout
    out.reconfigure(errors="replace")
    plan = json.loads(Path(sys.argv[1]).read_text("utf-8"))
    kind = WindowsWindow if sys.platform == "win32" else PtyWindow
    window, begun = kind(plan["argv"]), time.monotonic()
    reader = threading.Thread(target=read, args=(window,), daemon=True)
    reader.start()
    for step in plan["steps"]:
        wrong = act(window, *step)
        name = Path(step[1]).name if step[0] in ("file", "hold") else step[1]
        at = f"{clock()}, {time.monotonic() - begun:.1f} s"
        print(
            f"WINDOW {at}: {step[0]} {name}" + (f": FAILED: {wrong}" if wrong else "")
        )
        if wrong:
            window.kill()
            break
    until(lambda: window.code() is not None, 10)
    print("WINDOW the exit code:", window.code())
    window.close()
    reader.join(5)
    ends = [start for _, start in starts[1:]] + [None]
    for (typed, start), end in zip(starts, ends, strict=True):
        print(f"WINDOW typed: {typed}" if typed else "WINDOW from the start:")
        for line in plain(start, end).splitlines():
            if line.strip():
                print("SCREEN|" + line.rstrip())


if __name__ == "__main__":
    main()

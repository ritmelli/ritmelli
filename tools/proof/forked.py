import gc
import os
import subprocess
import sys
from contextlib import suppress
from importlib import import_module
from multiprocessing import Process
from multiprocessing.connection import Connection
from typing import Any, cast
from unittest.mock import patch


def import_app() -> None:
    os.environ["OPENBLAS_NUM_THREADS"] = "1"
    with suppress(BaseException):
        import ritmelli.features
        from ritmelli.transports import mock

        mock.discover(ritmelli.features)
        mock.executors("mock", mock.EFFECT_PACKAGES)


def import_once() -> None:
    from multiprocessing import forkserver

    forkserver.set_forkserver_preload(["forked_app"])
    with patch.dict(os.environ, PYTHONPATH=os.pathsep.join(sys.path)):
        forkserver.ensure_running()


def _run(ends: list[Connection], args: list[str]) -> None:
    for number, end in enumerate(ends):
        os.dup2(end.fileno(), number)
    sys.stdin = open(0)
    from ritmelli import app

    try:
        sys.exit(app.main(["--mock", *args]))
    finally:
        gc.collect()


class Forked:
    def __init__(self, args: list[str]) -> None:
        stdin, to_app = os.pipe()
        from_app, stdout = os.pipe()
        errors, stderr = os.pipe()
        ours = map(open, (to_app, from_app, errors), ("wb", "rb", "rb"))
        self.stdin, self.stdout, self.stderr = ours
        ends = [Connection(end) for end in (stdin, stdout, stderr)]
        popen: Any = import_module("multiprocessing.popen_forkserver").Popen
        try:
            self._app = popen(Process(target=_run, args=(ends, args)))
        except (EOFError, ConnectionError):
            raise EOFError("the app exited before it printed its ports") from None

    def wait(self, timeout: float | None = None) -> int:
        code = self._app.wait(timeout)
        if code is None:
            raise subprocess.TimeoutExpired("the app", cast(float, timeout))
        return code

    def kill(self) -> None:
        self._app.kill()

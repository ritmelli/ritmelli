from pathlib import Path
from unittest.mock import Mock

import pytest

from ritmelli.sources import children
from ritmelli.storage.legacy import folder
from ritmelli.transports import run
from ritmelli.transports.run_test import asked, quiet


def test_the_app_opens_with_no_youtube_process_only_when_the_system_refuses_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    errors = [RuntimeError, PermissionError(13, "Access is denied")]
    monkeypatch.setattr(children, "open_child", Mock(side_effect=errors))
    monkeypatch.setattr(folder, "base", lambda: tmp_path)
    quiet(monkeypatch, [])
    with pytest.raises(RuntimeError):
        run.served(0)
    running = run.served(0)
    contract = asked(f"127.0.0.1:{running.port}", "GET", "/api/contract")
    running.close()
    assert contract.status == 200
    assert capsys.readouterr().err == (
        "YouTube not warmed up, the first search or song opens its process:"
        " [Errno 13] Access is denied\n"
    )

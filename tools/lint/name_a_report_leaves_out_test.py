import ast
from pathlib import Path

import name_a_report_leaves_out as rule
import pytest

PLACES = "PLACES of reports/allowlist.py"
PROCESSES = "PROCESSES of reports/allowlist.py"
TYPES = "TYPES_OF_A_CHILD of reports/trace.py"
DRAIN = """\
def _drain(line: Line) -> None:
    while (job := line.get()) is not None:
        _ran(job)


def start(self) -> None:
    for line in (self._inbox, *self._lines):
        thread = threading.Thread(target=_drain, args=(line,), daemon=True)
"""
BUILD = """\
built, unread = _built()
with journal(data_folder / "logs", built):
    if unread:
        diagnostics.fault(unread, "build")
"""
AFTERMATH = """\
thread = Thread(
    target=_turns, args=(stopped, updater.read), name="aftermath", daemon=True
)
"""
WRITE = """\
self.child = open_child(app_argv("--session"), self.heard, log_unknown, None)
threading.Thread(target=self.write, daemon=True).start()
"""
PROCESS_OF = """\
VOICE_CHANGER = "voice_changer"
PROCESS_OF: dict[str, LiteralString] = {
    "--source": "source",
    "--analyze": "analysis",
    "--voice-changer": VOICE_CHANGER,
    "--session": "session",
}
"""
NOT_REMOTE = """\
class NotRemote(PermissionError):
    pass
"""
OCCURRENCES = {
    "#2134": ("kernel/keeper.py", DRAIN, 8, "_drain", PLACES),
    "#2257": ("ports/session/local_app.py", NOT_REMOTE, 1, "NotRemote", TYPES),
    "#2272": ("transports/run.py", BUILD, 4, "build", PLACES),
    "#2441": ("machine/aftermath/start.py", AFTERMATH, 1, "aftermath", PLACES),
    "#2755": ("ports/session/run.py", WRITE, 2, "write", PLACES),
    "#3054": ("ports/process/child.py", PROCESS_OF, 6, "session", PROCESSES),
}


def hits(path: str, source: str) -> list[tuple[int, str]]:
    return sorted(rule.check(Path(path), ast.parse(source), source))


def said(name: str, where: str) -> str:
    return (
        f"{name} is not in {where}, so a report leaves it out or says other."
        " Add it there."
    )


@pytest.mark.parametrize("pr", OCCURRENCES)
def test_each_occurrence_passes_only_with_its_name_in_the_list(
    pr: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    file, source, line, name, where = OCCURRENCES[pr]
    assert hits(f"src/ritmelli/{file}", source) == []
    monkeypatch.setitem(rule.LISTS, where, rule.LISTS[where] - {name})
    assert hits(f"src/ritmelli/{file}", source) == [(line, said(name, where))]

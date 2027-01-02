import ast
from pathlib import Path

import name_a_report_leaves_out as rule
import pytest

LOOK = """\
def watch(read: Callable[[], Devices]) -> Callable[[], None]:
    def look() -> None:
        while not stopped.wait(WATCH_S):
            devices = read()

    thread = Thread(target=look, daemon=True)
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
    "#2134": ("ports/sound_device/watch.py", LOOK, 6, "look", rule.PLACES),
    "#2257": ("ports/session/local_app.py", NOT_REMOTE, 1, "NotRemote", rule.TYPES),
    "#2272": ("transports/run.py", BUILD, 4, "build", rule.PLACES),
    "#2441": ("machine/aftermath/start.py", AFTERMATH, 1, "aftermath", rule.PLACES),
    "#2755": ("ports/session/run.py", WRITE, 2, "write", rule.PLACES),
    "#3054": ("ports/process/child.py", PROCESS_OF, 6, "session", rule.PROCESSES),
}


def hits(path: str, source: str) -> list[tuple[int, str]]:
    return sorted(rule.check(Path(path), ast.parse(source), source))


@pytest.mark.parametrize("pr", OCCURRENCES)
def test_each_occurrence_passes_only_with_its_name_in_the_list(
    pr: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    file, source, line, name, where = OCCURRENCES[pr]
    assert hits(f"src/ritmelli/{file}", source) == []
    monkeypatch.setitem(rule.LISTS, where, rule.LISTS[where] - {name})
    found = [(line, rule.MESSAGE.format(name, where))]
    assert hits(f"src/ritmelli/{file}", source) == found

import difflib
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import NamedTuple

FOLDER = Path("src/ritmelli/ports/win_volume")
RUN = FOLDER / "run.py"
MUTE = f"{FOLDER.as_posix()}/mic_mute_test.py"
NOTIFIED = f"{FOLDER.as_posix()}/mute_notifications_test.py"
COUNT = 12
SCENARIO = re.compile(r"^\S+::\S+ (PASSED|FAILED|SKIPPED)", re.M)
TOTAL = re.compile(r"^=+ (\d+ (?:passed|failed).* in [\d.]+s)", re.M)
HELD = "test_the_mute_windows_holds_is_read_until_the_microphone_leaves"
UNDONE = "test_a_mute_undone_between_two_reads_is_read_once"
VOLUME = "test_a_change_of_volume_leaves_the_read_as_the_mute_is"
NEXT = "test_a_new_lookup_ends_the_last_one_of_its_thread_also_when_windows_fails"
ENDS = "test_a_thread_that_ends_has_ended_its_notifications"
REFUSED = "test_a_registration_windows_refuses_gives_no_read_and_ends_nothing"
CLOSES = "test_the_end_of_the_program_asks_windows_nothing_of_a_registration_still_held"
READ = """        now = bool(self._endpoint.GetMute())
        last, self._seen = self._seen, self._mutes.count
        return now or self._seen != last
"""
EARLY = """        if self._endpoint.GetMute():
            return True
        last, self._seen = self._seen, self._mutes.count
        return self._seen != last
"""
LATE = """        last, self._seen = self._seen, self._mutes.count
        now = bool(self._endpoint.GetMute())
        return now or self._seen != last
"""
END = """        end = finalize(
            self,
            _unless_windows_fails,
            lambda: endpoint.UnregisterControlChangeNotify(listener),
        )
        end.atexit = False
"""
MUTED = """
    def muted(self) -> bool:
"""
DEL = """
    def __del__(self) -> None:
        _unless_windows_fails(
            lambda: self._endpoint.UnregisterControlChangeNotify(self._listener)
        )
"""
AFTER = """        told = self._mutes.count != self._seen
        now = bool(self._endpoint.GetMute())
        self._seen = self._mutes.count
        return now or told
"""
OWN = """        from threading import get_ident

        owner = get_ident()

        def ending() -> None:
            if get_ident() == owner:
                endpoint.UnregisterControlChangeNotify(listener)

        end = finalize(self, _unless_windows_fails, ending)
        end.atexit = False
"""
ASKED = "        return _unless_windows_fails(self.registration.muted)\n"
FIRST_ENDS = """        answer = _unless_windows_fails(self.registration.muted)
        if answer is None and not hasattr(self, "asked"):
            self.registration = None
        self.asked = True
        return answer
"""
FIRST_TAKES = """        answer = _unless_windows_fails(self.registration.muted)
        if answer is None and not hasattr(self, "asked"):
            self.registration._seen = self.registration._mutes.count
        self.asked = True
        return answer
"""
REPEATS = """        answer = _unless_windows_fails(self.registration.muted)
        if answer is None and getattr(self, "said", False):
            return True
        self.said = answer
        return answer
"""
SECOND_ENDS = """        answer = _unless_windows_fails(self.registration.muted)
        self.failed = getattr(self, "failed", 0) + 1 if answer is None else 0
        if self.failed == 2:
            self.registration = None
        return answer
"""
SECOND_TAKES = SECOND_ENDS.replace(
    "self.registration = None",
    "self.registration._seen = self.registration._mutes.count",
)
ASKS_AGAIN = """        answer = _unless_windows_fails(self.registration.muted)
        if answer is None:
            answer = _unless_windows_fails(self.registration.muted)
        return answer
"""
LAST = "        self._last.registration = None\n"
NEW = LAST + "        lookup = self._last = _Lookup()\n"
OF_THE_THREAD = """        thread = core_audio().__dict__.setdefault("thread", local())
        getattr(thread, "last", self._last).registration = None
        lookup = self._last = thread.last = _Lookup()
"""
SAME = """        if target != getattr(self, "_target", None):
            self._last.registration = None
        self._target = target
"""
RETURNED = "        return None if lookup.registration is None else lookup.muted\n"
KEPT = """        held = lookup.registration
        return None if held is None else lambda: _unless_windows_fails(held.muted)
"""
REGISTERED = """    endpoint.RegisterControlChangeNotify(listener)
    return _Registration(endpoint, mutes, listener)
"""
BEFORE = """    registration = _Registration(endpoint, mutes, listener)
    endpoint.RegisterControlChangeNotify(listener)
    return registration
"""


class Cut(NamedTuple):
    name: str
    old: str
    new: str
    scenario: str
    seen: str
    file: str = NOTIFIED


CUTS = [
    Cut(
        "self.count += 1 into pass",
        "self.count += 1",
        "pass",
        UNDONE,
        r"assert \(False, False\) == \(True, False\)",
    ),
    Cut(
        "self.count += 1 into self.count = 1",
        "self.count += 1",
        "self.count = 1",
        UNDONE,
        r"assert \(False, False\) == \(True, False\)",
    ),
    Cut(
        "count each notification, not only those of a mute",
        "if notification.contents.muted:",
        "if notification:",
        VOLUME,
        r"assert True is False",
    ),
    Cut(
        "take the context out of VolumeNotification",
        '[("context", GUID), ("muted", c_int)]',
        '[("muted", c_int)]',
        VOLUME,
        r"assert True is False",
    ),
    Cut(
        "the read says muted before it keeps the count",
        READ,
        EARLY,
        VOLUME,
        r"assert True is False",
    ),
    Cut(
        "the read keeps the count before it asks Windows",
        READ,
        LATE,
        UNDONE,
        r"assert \(False, False\) == \(True, False\)",
    ),
    Cut(
        "a mute that comes while Windows answers the read is lost",
        READ,
        AFTER,
        UNDONE,
        r"assert \(False, False\) == \(True, False\)",
    ),
    Cut(
        "a mute that comes while Windows registers the listener is lost",
        "endpoint, mutes, 0\n",
        "endpoint, mutes, mutes.count\n",
        UNDONE,
        r"assert \(False, False\) == \(True, False\)",
    ),
    Cut(
        "the first read of a lookup ends the registration when Windows fails it",
        ASKED,
        FIRST_ENDS,
        UNDONE,
        r"assert \[None, None, None, None\] == \[None, True, True, None\]",
    ),
    Cut(
        "the first read of a lookup loses the mute when Windows fails it",
        ASKED,
        FIRST_TAKES,
        UNDONE,
        r"assert \[None, False, True, None\] == \[None, True, True, None\]",
    ),
    Cut(
        "a read that Windows fails repeats the mute of the one before",
        ASKED,
        REPEATS,
        UNDONE,
        r"assert \[None, True, True, True\] == \[None, True, True, None\]",
    ),
    Cut(
        "two reads in a row that Windows fails end the registration",
        ASKED,
        SECOND_ENDS,
        UNDONE,
        r"assert \[None, None, None, None\] == \[None, None, True, False\]",
    ),
    Cut(
        "two reads in a row that Windows fails lose the mute",
        ASKED,
        SECOND_TAKES,
        UNDONE,
        r"assert \[None, None, False, False\] == \[None, None, True, False\]",
    ),
    Cut(
        "a read that Windows fails asks once more",
        ASKED,
        ASKS_AGAIN,
        UNDONE,
        r"Left contains 4 more items, first extra item: 'GetMute'",
    ),
    Cut(
        "a mute told with an empty context is not counted",
        "if notification.contents.muted:",
        "if notification.contents.muted and notification.contents.context != GUID():",
        UNDONE,
        r"AssertionError: told with an empty context",
    ),
    Cut(
        "one digit of the id of the listener",
        "352752AF4F89",
        "352752AF4F88",
        UNDONE,
        r"assert None is not None",
    ),
    Cut(
        "the read of a thread that ended keeps its registration",
        "class _Lookup(local):",
        "class _Lookup:",
        ENDS,
        r"assert \(\[\(.*\], \d+\) == \(\[\], 0\)",
    ),
    Cut(
        "nothing ends a registration",
        END,
        "",
        ENDS,
        r"assert \(\[\(.*\], \d+\) == \(\[\], 0\)",
    ),
    Cut(
        "let go of the pointer before the end of the registration",
        "endpoint.UnregisterControlChangeNotify(listener)",
        "endpoint.UnregisterControlChangeNotify(None)",
        ENDS,
        r"assert \(\[\(.*\], \d+\) == \(\[\], 0\)",
    ),
    Cut(
        "a __del__ ends the registration, after the collector let go of its pointers",
        END + MUTED + READ,
        "        self._listener = listener\n" + MUTED + READ + DEL,
        NEXT,
        r"assert \('RegisterCon.*, 1\) == \('Unregister.*, 0\)",
    ),
    Cut(
        "only the thread that registered ends the registration",
        END,
        OWN,
        NEXT,
        r"AssertionError: functools.partial\(<function in_a_thread",
    ),
    Cut(
        "the old read still asks Windows",
        RETURNED,
        KEPT,
        NEXT,
        r"assert \[True, True, True\] == \[None, None, True\]",
    ),
    Cut(
        "a new lookup does not end the last one",
        LAST,
        "",
        NEXT,
        r"assert \[True, True, True\] == \[None, None, True\]",
    ),
    Cut(
        "a new lookup of the same microphone does not end the last one",
        LAST,
        SAME,
        NEXT,
        r"assert \[None, True, True\] == \[None, None, True\]",
    ),
    Cut(
        "all the lookups share one place",
        "lookup = self._last = _Lookup()",
        "lookup = self._last",
        NEXT,
        r"assert \[True, True, True\] == \[None, None, True\]",
    ),
    Cut(
        "a second MicMute ends the lookup of the first, on the same thread",
        NEW,
        OF_THE_THREAD,
        NEXT,
        r"assert \[None, None, None\] == \[None, None, True\]",
    ),
    Cut(
        "the lookup of another thread hides the one of this thread",
        "class MicMute(local):",
        "class MicMute:",
        NEXT,
        r"assert \(\[\(.*\], 'GetMute'\) == \(\[\], 'Unregis",
    ),
    Cut(
        "the error of the end of a registration gets out",
        "            _unless_windows_fails,\n",
        "",
        HELD,
        r"PytestUnraisableExceptionWarning",
        MUTE,
    ),
    Cut(
        "hold no pointer to the listener",
        "mutes.QueryInterface(core_audio().IAudioEndpointVolumeCallback)",
        "mutes",
        HELD,
        r"ArgumentError|TypeError",
        MUTE,
    ),
    Cut(
        "an OSError at the end of a registration gets out",
        "    except (COMError, OSError):\n",
        "    except COMError:\n",
        NEXT,
        r"assert \('Unregister.*, \d+\) == \('Unregister.*, 0\)",
    ),
    Cut(
        "end what Windows refused to register",
        REGISTERED,
        BEFORE,
        REFUSED,
        r"Left contains one more item: 'UnregisterControlChangeNotify'|\+ .*'Unregister",
    ),
    Cut(
        "the end of the program ends what is still held",
        "        end.atexit = False\n",
        "",
        CLOSES,
        r"assert \(0, 'Activate.*Unregister",
        MUTE,
    ),
]


def scenarios(*tests: str) -> tuple[int, list[str], str]:
    done = subprocess.run(
        [sys.executable, "-m", "pytest", "-vv", *tests],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        env=os.environ | {"PYTHONDONTWRITEBYTECODE": "1", "COLUMNS": "200"},
        timeout=120,
    )
    text = done.stdout.decode("utf-8", "replace").replace("\r", "")
    return done.returncode, SCENARIO.findall(text), text


def passed() -> bool:
    code, told, text = scenarios(MUTE, NOTIFIED)
    good = code == 0 and told == ["PASSED"] * COUNT
    print(f"CONTROL: exit {code}, {len(told)} scenarios\n{TOTAL.findall(text)}")
    if not good:
        print(text)
    return good


def fails(cut: Cut) -> bool:
    source = RUN.read_bytes().decode()
    if source.count(cut.old) != 1:
        print(f"the text to cut is there {source.count(cut.old)} times: {cut.old!r}")
        return False
    left = source.replace(cut.old, cut.new)
    lines = source.splitlines(), left.splitlines()
    print("\n".join(difflib.unified_diff(*lines, "a", "b", n=1, lineterm="")))
    RUN.write_bytes(left.encode())
    try:
        code, told, text = scenarios(f"{cut.file}::{cut.scenario}")
    finally:
        RUN.write_bytes(source.encode())
    errors = re.findall(r"^E  .*", text.partition("= FAILURES =")[2], re.M)
    print("\n".join(errors[:8]))
    seen = any(re.search(cut.seen, line) for line in errors)
    print(f"{cut.file}::{cut.scenario}\nexit {code}, {told}\n{TOTAL.findall(text)}")
    good = code == 1 and bool(told) and set(told) == {"FAILED"} and seen
    if not good:
        print(text)
    return good


def main() -> int:
    wrong = [] if passed() else ["control"]
    for number, cut in enumerate(CUTS, 1):
        print(f"\n##### CUT {number}: {cut.name}")
        good = fails(cut)
        print(f"=> {'fails as the card says' if good else 'WRONG'}")
        wrong += [] if good else [cut.name]
    print()
    wrong += [] if passed() else ["control after the cuts"]
    print(f"\n{len(CUTS)} cuts, wrong: {wrong}")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())

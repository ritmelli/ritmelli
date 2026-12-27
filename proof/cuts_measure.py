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
SCENARIO = re.compile(r"^(\S+::\S+) (PASSED|FAILED|SKIPPED|ERROR)", re.M)
TOTAL = re.compile(r"^=+ (\d+ (?:passed|failed).* in [\d.]+s)", re.M)
HELD = "test_the_mute_windows_holds_is_read_until_the_microphone_leaves"
UNDONE = "test_a_mute_undone_between_two_reads_is_read_once"
VOLUME = "test_a_change_of_volume_leaves_the_read_as_the_mute_is"
NEXT = "test_a_new_lookup_ends_the_last_one_of_its_thread_also_when_windows_fails"
ENDS = "test_a_thread_that_ends_has_ended_its_notifications"
REFUSED = "test_a_registration_windows_refuses_gives_no_read_and_ends_nothing"
CLOSES = "test_the_end_of_the_program_asks_windows_nothing_of_a_registration_still_held"
FAILED = "test_a_lookup_windows_fails_finds_no_mute_and_the_next_one_does"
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
END = """        self.end = finalize(
            self,
            _unless_windows_fails,
            lambda: endpoint.UnregisterControlChangeNotify(listener),
        )
"""
WEAK = """        self._listener, mine = listener, ref(self)

        def ending() -> None:
            if gone := mine():
                gone._endpoint.UnregisterControlChangeNotify(gone._listener)

        self.end = finalize(self, _unless_windows_fails, ending)
"""
AFTER = """        told = self._mutes.count != self._seen
        now = bool(self._endpoint.GetMute())
        self._seen = self._mutes.count
        return now or told
"""
ASKED = "            return None if asked is None else _unless_windows_fails(asked.muted)\n"
ANSWER = """            if asked is None:
                return None
            answer = _unless_windows_fails(asked.muted)
"""
FIRST_ENDS = f"""{ANSWER}            if answer is None and not hasattr(asked, "asked"):
                _own.held.pop(key).end()
            asked.asked = True
            return answer
"""
FIRST_TAKES = f"""{ANSWER}            if answer is None and not hasattr(asked, "asked"):
                asked._seen = asked._mutes.count
            asked.asked = True
            return answer
"""
REPEATS = f"""{ANSWER}            if answer is None and getattr(asked, "said", False):
                return True
            asked.said = answer
            return answer
"""
SECOND_ENDS = f"""{ANSWER}            asked.failed = getattr(asked, "failed", 0) + 1 if answer is None else 0
            if asked.failed == 2:
                _own.held.pop(key).end()
            return answer
"""
SECOND_TAKES = SECOND_ENDS.replace(
    "_own.held.pop(key).end()", "asked._seen = asked._mutes.count"
)
ASKS_AGAIN = f"""{ANSWER}            if answer is None:
                answer = _unless_windows_fails(asked.muted)
            return answer
"""
FOUND = 'asked = getattr(_own, "held", {}).get(key)'
SHARED = """here = getattr(_own, "held", {}).items()
            asked = next((each for (mute, _), each in here if mute() is key[0]()), None)
"""
LAST = "        _end_unread(self)\n"
UNREAD_STAYS = """        for each in [each for each in _own.held if each[0]() is self]:
            _own.held.pop(each).end()
"""
SAME = """        same = target == getattr(self, "_target", None)
        _end_unread(target if same else self)
        self._target = target
"""
KEY = "        key = ref(self, _end_unread), ref(muted, _end_unread)\n"
ENDS_WHERE_IT_RUNS = f"""{KEY}        finalize(muted, registration.end)
"""
THREAD = "            _own.held, _own.life = dict[Any, _Registration](), deque[None]()\n"
OUTLIVES = f"""{THREAD}            core_audio().__dict__.setdefault("lives", []).extend([_own.held, _own.life])
"""
UNREGISTERS = "endpoint.UnregisterControlChangeNotify(listener)"
ENDED = "            _own.held.pop((mute, read), ended).end()\n"
STAYS = """            ended.end()
            _own.held.pop((mute, read), None)
"""
NOTE = """_own = local()


def _end_unread(asks: object) -> None:
"""
WAITS = """_own, _lock = local(), __import__("threading").RLock()
_unlocked = _unless_windows_fails


def _unless_windows_fails(ask: Any) -> Any:
    with _lock:
        return _unlocked(ask)


def _end_unread(asks: object) -> None:
    if not _lock.acquire(timeout=1):
        raise TimeoutError("the note waits for the thread that looked up")
    _lock.release()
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
        "a registration ends with its MicMute, though its read is there",
        "(mute() or read())",
        "mute()",
        UNDONE,
        r"assert \(None, None\) == \(True, False\)",
    ),
    Cut(
        "the read of a thread that ended keeps its registration",
        FOUND,
        "asked = registration",
        ENDS,
        r"assert \(\[\], 1\) == \(\[\], 0\)",
    ),
    Cut(
        "nothing ends a registration",
        UNREGISTERS,
        "None",
        ENDS,
        r"assert \(\[\(.*\], \d+\) == \(\[\], 0\)",
    ),
    Cut(
        "let go of the pointer before the end of the registration",
        UNREGISTERS,
        "endpoint.UnregisterControlChangeNotify(None)",
        ENDS,
        r"assert \(\[\(.*\], \d+\) == \(\[\], 0\)",
    ),
    Cut(
        "the end looks for both pointers after the registration let go of them",
        END,
        WEAK,
        ENDS,
        r"assert \(\[\], 1\) == \(\[\], 0\)",
    ),
    Cut(
        "a registration ends where the last thing that holds it is let go of",
        "        self._as_the_thread_ends = ref(_own.life, self.end)\n",
        "",
        ENDS,
        r"assert \{\d+, \d+\} == \{\d+\}",
    ),
    Cut(
        "a finalizer ends the registration in the thread it runs on, inside OnNotify",
        KEY,
        ENDS_WHERE_IT_RUNS,
        ENDS,
        r"assert \[\((\['Activate', 'Reg\w+', 'Activate', 'Reg\w+'), 'Unregister\w+', .*\1\], 6\)",
    ),
    Cut(
        "a lookup does not answer the note of another thread",
        LAST,
        UNREAD_STAYS,
        ENDS,
        r"assert \[.*, 6\), \(\['Activate', 'Reg\w+', 'Activate', 'Reg\w+', 'Activate',",
    ),
    Cut(
        "a lookup answers only one of the notes",
        ENDED,
        f"{ENDED}            break\n",
        ENDS,
        r"assert \[.*, 6\), \(.*'Reg\w+', 'Unregister\w+', 'Activate', ",
    ),
    Cut(
        "a note waits for the thread that looked up, inside its call to Windows",
        NOTE,
        WAITS,
        ENDS,
        r"TimeoutError: the note waits for the thread that looked up",
    ),
    Cut(
        "a thread that ends does not answer the note of another thread",
        THREAD,
        OUTLIVES,
        ENDS,
        r"assert \(\[\(.*\], 4\) == \(\[\], 0\)",
    ),
    Cut(
        "a registration is ended twice",
        UNREGISTERS,
        f"[{UNREGISTERS} for _ in range(2)]",
        ENDS,
        r"Left contains one more item: 'UnregisterControlChangeNotify'",
    ),
    Cut(
        "a finalizer ends the registration in the thread it runs on, with no notification",
        KEY,
        ENDS_WHERE_IT_RUNS,
        NEXT,
        r"assert \(\['Reg\w+', 'Unregister\w+'\], \d\) == \(\['Activate', 'Reg\w+'\], 2\)",
    ),
    Cut(
        "a read does not answer the note of another thread",
        "            _end_unread(key)\n",
        "",
        NEXT,
        r"assert \('RegisterCon.*, 2\) == \('Unregister.*, 0\)",
    ),
    Cut(
        "the old read still asks Windows",
        FOUND,
        "asked = registration",
        NEXT,
        r"assert \[True, True, True\] == \[None, None, True\]",
    ),
    Cut(
        "an old read answers from the new lookup",
        f"{FOUND}\n",
        SHARED,
        NEXT,
        r"assert \[True, True, True\] == \[None, None, True\]",
    ),
    Cut(
        "a new lookup does not end the last one",
        LAST,
        LAST.replace("self", "target"),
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
        "a second MicMute ends the lookup of the first, on the same thread",
        'if not hasattr(_own, "held"):',
        "if True:",
        NEXT,
        r"assert \[None, None, None\] == \[None, None, True\]",
    ),
    Cut(
        "all the threads share one place, so the lookup of another ends the one of this",
        "_own = local()",
        "_own = SimpleNamespace()",
        NEXT,
        r"assert \(0, \[\(.*\]\) == \(1, \[\]\)",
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
        r"^E +OSError$",
    ),
    Cut(
        "a registration whose end raises an error of the program is still found",
        ENDED,
        STAYS,
        FAILED,
        r"assert \[False\] == \[None\]",
        MUTE,
    ),
    Cut(
        "an end takes for sure that no other end came inside it",
        "pop((mute, read), ended)",
        "pop((mute, read))",
        FAILED,
        r"KeyError",
        MUTE,
    ),
    Cut(
        "end what Windows refused to register",
        REGISTERED,
        BEFORE,
        REFUSED,
        r"Left contains one more item: 'UnregisterControlChangeNotify'|\+ .*'Unregister",
    ),
    Cut(
        "a registration ends with its read, though its MicMute is there",
        "(mute() or read())",
        "read()",
        CLOSES,
        r"assert \(0, 'Activate.*Unregister",
        MUTE,
    ),
    Cut(
        "the end of the program ends what is still held",
        "        self.end.atexit = False\n",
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
    return done.returncode, [*dict(SCENARIO.findall(text)).values()], text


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
    before, _, failures = text.partition("= FAILURES =")
    errors = re.findall(r"^E  .*", failures + before, re.M)
    print("\n".join(errors[:8]))
    seen = any(re.search(cut.seen, line) for line in errors)
    print(f"{cut.file}::{cut.scenario}\nexit {code}, {told}\n{TOTAL.findall(text)}")
    good = code == 1 and bool(told) and {*told} <= {"FAILED", "ERROR"} and seen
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

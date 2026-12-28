import difflib
import hashlib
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
NEXT = "test_replacing_a_lookup"
ENDS = "test_thread_exit"
REFUSED = f"{ENDS}[RegisterControlChangeNotify]"
CLOSES = "test_shutdown_leaves_registrations_alone"
FAILED = "test_a_lookup_windows_fails_finds_no_mute_and_the_next_one_does"
START = "        last, mutes = self._seen, self._mutes\n"
PENDING = '        before = mutes.__dict__.get("state")\n'
GET = "        now, told = bool(self.endpoint.GetMute()), mutes.state\n"
BASELINE = '            polled = mutes.__dict__.setdefault("state", mutes.after(told, now))\n'
POLL = "            polled = mutes.after(max(last, before) if last else before, now)\n"
TAKE = "        self._seen = max(polled, told)\n"
RESULT = "        return now or self._seen[0] > (last[0] if last else 0)\n"
READ = START + PENDING + GET + "        if before is None:\n" + BASELINE + "        else:\n" + POLL + TAKE + RESULT
EARLY = READ.replace(GET, GET + "        if now:\n            return True\n")
LATE = READ.replace(GET, "        told, now = mutes.state, bool(self.endpoint.GetMute())\n")
PREVIOUS = """        last, before = self._seen, self._mutes.state
        now = bool(self.endpoint.GetMute())
        polled = self._mutes.after(max(last, before) if last else before, now)
        self._seen = max(polled, self._mutes.state)
        self._mutes.__dict__.setdefault("state", polled)
        return now or self._seen[0] > (last[0] if last else 0)
"""
PUBLISH = "self.state = self.after(before, notification.contents.muted)"
MISSED = r"assert \(False, False, False\) == \(False, True, False\)"
END = "        self.end = finalize(self, _unless_windows_fails, self._unregister)\n"
ON_EXIT = """        self.end.atexit = False
        self._on_exit = ref(_own.life, self.end)
"""
LAST_HOLDER = """        endpoint, listener = self.endpoint, self._listener
        self.end = finalize(
            self, _unless_windows_fails,
            lambda: endpoint.UnregisterControlChangeNotify(listener),
        )
"""
RELEASE = "            del self._listener, self.endpoint\n"
ELSEWHERE = """            held = [self._listener, self.endpoint]
            del self._listener, self.endpoint
            thread = Thread(target=held.clear)
            thread.start()
            thread.join()
"""
AFTER = READ.replace(TAKE, """        reported = max(polled, told)
        self._seen = max(polled, self._mutes.state)
""").replace(RESULT, RESULT.replace("self._seen", "reported"))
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
                asked._seen = asked._mutes.state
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
    "_own.held.pop(key).end()", "asked._seen = asked._mutes.state"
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
UNREGISTERS = "self.endpoint.UnregisterControlChangeNotify(self._mutes)"
ENDED = "            _own.held.pop((mute, read), ended).end()\n"
STAYS = """            ended.end()
            _own.held.pop((mute, read), None)
"""
NOTE = """_own = local()


def _end_unread(asks: object) -> None:
"""
WAIT_TIMEOUT = "TimeoutError: the note waits for the thread that looked up"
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
REGISTERED = "            self.endpoint.RegisterControlChangeNotify(self._mutes)\n"
REFUSAL = "        except BaseException:\n" + RELEASE + "            raise\n"
BEFORE = REFUSAL.replace(RELEASE, f"            {UNREGISTERS}\n" + RELEASE)
FINALLY = "        finally:\n"
END_BODY = f"""            {UNREGISTERS}
        finally:
{RELEASE}"""
NO_LISTENER = """            del self._listener
            self.endpoint.UnregisterControlChangeNotify(None)
        finally:
            del self.endpoint
"""
TOO_LATE = """            del self._listener, self.endpoint
        finally:
            if hasattr(self, "endpoint"):
                self.endpoint.UnregisterControlChangeNotify(self._mutes)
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
        "discard the mute notification",
        PUBLISH,
        "pass",
        UNDONE,
        MISSED,
    ),
    Cut(
        "give every mute the same count",
        "mutes + unmuted",
        "1",
        UNDONE,
        r"assert \(False, False\) == \(True, False\)",
    ),
    Cut(
        "mark every volume notification as a new mute",
        PUBLISH,
        "self.state = self.state[0] + 1, False",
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
        "the read says muted before it records the latest mute",
        READ,
        EARLY,
        VOLUME,
        r"assert True is False",
    ),
    Cut(
        "the read records the latest mute before it asks Windows",
        READ,
        LATE,
        UNDONE,
        r"assert \(False, True\) == \(True, False\)",
    ),
    Cut(
        "a poll consumes a mute that arrived after it checked for a notification",
        READ,
        AFTER,
        UNDONE,
        MISSED,
    ),
    Cut(
        "a mute that comes while Windows registers the listener is lost",
        REGISTERED,
        REGISTERED + "            self._seen = self._mutes.state if self._mutes.state[0] else None\n",
        UNDONE,
        r"assert \(False, False\) == \(True, False\)",
    ),
    Cut(
        "the first read of a lookup ends the registration when Windows fails it",
        ASKED,
        FIRST_ENDS,
        UNDONE,
        r"assert \[None, None, None, None, None\] == \[None, None, True, True, None\]",
    ),
    Cut(
        "the first read of a lookup loses the mute when Windows fails it",
        ASKED,
        FIRST_TAKES,
        UNDONE,
        r"assert \[None, None, False, True, None\] == \[None, None, True, True, None\]",
    ),
    Cut(
        "a read that Windows fails repeats the mute of the one before",
        ASKED,
        REPEATS,
        UNDONE,
        r"assert \[None, None, True, True, True\] == \[None, None, True, True, None\]",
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
        "ignore a mute with an empty context",
        PUBLISH,
        "if notification.contents.context != GUID():\n                " + PUBLISH,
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
        r"assert \(None, None, None\) == \(False, True, False\)",
    ),
    Cut(
        "the read of a thread that ended calls its discarded registration",
        FOUND,
        "asked = registration",
        ENDS,
        r"AttributeError: '_Registration' object has no attribute 'endpoint'",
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
        END_BODY,
        NO_LISTENER,
        ENDS,
        r"assert \(\[\(.*\], \d+\) == \(\[\], 0\)",
    ),
    Cut(
        "the end looks for both pointers after the registration let go of them",
        END_BODY,
        TOO_LATE,
        ENDS,
        r"assert \(\[\(.*\], \d+\) == \(\[\], 0\)",
    ),
    Cut(
        "a registration ends where the last thing that holds it is let go of",
        END + ON_EXIT,
        LAST_HOLDER,
        ENDS,
        r"assert \(\[\(.*\], \d+\) == \(\[\], 0\)",
    ),
    Cut(
        "a finalizer ends the registration in the thread it runs on, inside OnNotify",
        KEY,
        ENDS_WHERE_IT_RUNS,
        ENDS,
        r"assert \{\d+, \d+(, \d+)*\} == \{\d+\}",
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
        WAIT_TIMEOUT,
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
        r"'UnregisterControlChangeNotify', 'UnregisterControlChangeNotify'",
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
        r"assert \(\['UnregisterControlChangeNotify', 'Activate', 'RegisterControlChangeNotify'\], 2\) == "
        r"\(\['Activate', 'RegisterControlChangeNotify', 'UnregisterControlChangeNotify'\], 0\)",
    ),
    Cut(
        "the old read still asks Windows",
        "        def muted() -> bool | None:\n",
        """        endpoint = registration.endpoint

        def muted() -> bool | None:
            return _unless_windows_fails(lambda: bool(endpoint.GetMute()))
""",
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
        "self, _unless_windows_fails, self._unregister",
        "self, self._unregister",
        HELD,
        r"COMError: .*unplugged",
        MUTE,
    ),
    Cut(
        "hold no pointer to the listener",
        "CopyComPointer(source, ctypes.byref(self._listener))",
        "pass",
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
        r"AttributeError: '_Registration' object has no attribute 'endpoint'",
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
        REFUSAL,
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
    Cut(
        "a captured frame keeps the endpoint",
        FINALLY + RELEASE,
        FINALLY + "            del self._listener\n",
        ENDS,
        r"assert \(\[\], 1\) == \(\[\], 0\)",
    ),
    Cut(
        "a captured frame keeps the listener",
        FINALLY + RELEASE,
        FINALLY + "            del self.endpoint\n",
        ENDS,
        r"assert \(\[\], 1\) == \(\[\], 0\)",
    ),
    Cut(
        "the owner unregisters but hands both pointers to another thread to release",
        FINALLY + RELEASE,
        FINALLY + ELSEWHERE,
        ENDS,
        r"assert \{\d+, \d+(, \d+)*\} == \{\d+\}",
    ),
    Cut(
        "a captured finalizer constructor holds the thread marker past join",
        END + ON_EXIT,
        END.replace("finalize(self,", "finalize(_own.life,") + "        self.end.atexit = False\n",
        ENDS,
        r"assert \(\[\(.*\], 4\) == \(\[\], 0\)",
    ),
    Cut(
        "a captured from_param frame holds the listener pointer",
        REGISTERED,
        REGISTERED.replace("self._mutes", "self._listener"),
        ENDS,
        r"assert \(\[\], 1\) == \(\[\], 0\)",
    ),
    Cut(
        "a captured QueryInterface frame holds the listener",
        """        self._mutes, self._listener = audio.MuteNotifications(), audio.Listener()
        try:
            source = audio.Listener.from_param(self._mutes)
            CopyComPointer(source, ctypes.byref(self._listener))
""",
        "        self._mutes = audio.MuteNotifications()\n        try:\n            self._listener = self._mutes.QueryInterface(audio.IAudioEndpointVolumeCallback)\n",
        ENDS,
        r"assert \(\[\], 1\) == \(\[\], 0\)",
    ),
    Cut(
        "a captured QueryInterface frame holds the activated endpoint",
        "return device.Activate(control._iid_, ALL_CONTEXTS, None)",
        "return device.Activate(control._iid_, ALL_CONTEXTS, None).QueryInterface(control)",
        ENDS,
        r"assert \(\[\], 2\) == \(\[\], 0\)",
    ),
    Cut(
        "a volume change while muted invents another mute",
        PUBLISH,
        PUBLISH.replace("self.after(before,", "self.after((before[0], True),"),
        VOLUME,
        r"assert True is False",
    ),
    Cut(
        "one microphone reports another microphone's mute",
        "self._mutes, self._listener = audio.MuteNotifications(), audio.Listener()",
        'self._mutes = vars(audio).setdefault("shared", audio.MuteNotifications())\n'
        '        self._listener = audio.Listener()\n'
        '        self._seen = self._mutes.state if self._mutes.state[0] else None',
        UNDONE,
        r"assert \(True, True\) == \(True, False\)",
    ),
    Cut(
        "the refused registration leaves the endpoint in the sample",
        REFUSAL,
        REFUSAL.replace("self._listener, self.endpoint", "self._listener"),
        REFUSED,
        r"assert \(\[\], 1\) == \(\[\], 0\)",
    ),
    Cut(
        "the refused registration leaves the listener in the sample",
        REFUSAL,
        REFUSAL.replace("self._listener, self.endpoint", "self.endpoint"),
        REFUSED,
        r"assert \(\[\], 1\) == \(\[\], 0\)",
    ),
    Cut(
        "hand both pointers to another thread during owner exit after refusal",
        REFUSAL,
        REFUSAL.replace(RELEASE, """            held = [self._listener, self.endpoint]
            del self._listener, self.endpoint

            def elsewhere(marker):
                thread = Thread(target=held.clear)
                thread.start()
                thread.join()

            self._on_exit = ref(_own.life, elsewhere)
"""),
        REFUSED,
        r"assert \{\d+, \d+(, \d+)*\} == \{\d+\}",
    ),
    Cut(
        "a volume change invents a mute after GetMute saw it first",
        TAKE,
        "        self._seen = self._mutes.state\n",
        HELD,
        r"assert True is False",
        MUTE,
    ),
    Cut(
        "a stale poll hides the unmute delivered during the read",
        PENDING + GET,
        GET + PENDING,
        VOLUME,
        r"assert \(False, False\) == \(True, False\)",
    ),
    Cut(
        "the poll writes an old snapshot over a brief mute",
        TAKE,
        TAKE + "        self._mutes.state = self._seen\n",
        UNDONE,
        MISSED,
    ),
    Cut(
        "a polled unmute makes a queued volume change count as another mute",
        TAKE,
        TAKE + "        if not now:\n            self._mutes.state = polled\n",
        VOLUME,
        r"assert True is False",
    ),
    Cut(
        "forget the polled unmute before the next muted sample",
        POLL,
        "            polled = mutes.after(before, now)\n",
        VOLUME,
        r"assert True is False",
    ),
    Cut(
        "advance the listener past a queued unmuted volume change",
        TAKE,
        TAKE + "        if now:\n            self._mutes.state = polled\n",
        VOLUME,
        r"assert True is False",
    ),
    Cut(
        "expect a notification for a mute already on at lookup",
        BASELINE,
        "            polled = mutes.after(told, now)\n",
        NEXT,
        r"assert \[None, None, False\] == \[None, None, True\]",
    ),
    Cut(
        "let the poll count an initial mute the listener never counted when the first callback is an unmute during GetMute",
        READ,
        PREVIOUS,
        VOLUME,
        r"assert \(False, False\) == \(True, False\)",
    ),
    Cut(
        "the first unmute publishes a stale starting count after the first read",
        'before = self.__dict__.setdefault("state", self.state)',
        "before = self.state",
        VOLUME,
        r"assert \(False, False\) == \(True, False\)",
    ),
]


def scenarios(*tests: str) -> tuple[int, list[str], str]:
    done = subprocess.run(
        [sys.executable, "-B", "-m", "pytest", "-vv", *tests],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        env=os.environ | {"PYTHONDONTWRITEBYTECODE": "1", "COLUMNS": "200"},
        timeout=120,
    )
    text = done.stdout.decode("utf-8", "replace").replace("\r", "")
    return done.returncode, [outcome for _, outcome in SCENARIO.findall(text)], text


def passed() -> bool:
    code, told, text = scenarios(MUTE, NOTIFIED)
    good = code == 0 and told == ["PASSED"] * COUNT
    print(f"CONTROL: exit {code}, {len(told)} scenarios\n{TOTAL.findall(text)}")
    if not good:
        print(text)
    return good


def verify(expected: bytes) -> None:
    assert hashlib.sha256(RUN.read_bytes()).digest() == hashlib.sha256(expected).digest()


def fails(cut: Cut, original: bytes) -> bool:
    verify(original)
    source = original.decode()
    if source.count(cut.old) != 1:
        print(f"the text to cut is there {source.count(cut.old)} times: {cut.old!r}")
        return False
    left = source.replace(cut.old, cut.new)
    lines = source.splitlines(), left.splitlines()
    print("\n".join(difflib.unified_diff(*lines, "a", "b", n=1, lineterm="")))
    RUN.write_bytes(left.encode())
    try:
        verify(left.encode())
        cases = [f"{cut.file}::{cut.scenario}"]
        if cut.scenario == ENDS:
            cases = [f"{cases[0]}[{outcome}]" for outcome in ("return", "raise")]
        results = [fails_as_expected(case, cut.seen) for case in cases]
        verify(left.encode())
        return all(results)
    finally:
        RUN.write_bytes(original)
        verify(original)


def failure_lines(text: str, expected: str) -> list[str]:
    before, _, failures = text.partition("= FAILURES =")
    errors = re.findall(r"^E  .*", failures, re.M)
    if expected == WAIT_TIMEOUT and failures and WAIT_TIMEOUT in before.splitlines():
        errors.insert(0, WAIT_TIMEOUT)
    return errors


def test_callback_timeout() -> None:
    leak = "E       assert ([], 1) == ([], 0)"
    report = f"=== FAILURES ===\n{leak}"
    assert failure_lines(f"{WAIT_TIMEOUT}\n{report}", WAIT_TIMEOUT) == [WAIT_TIMEOUT, leak]
    assert failure_lines(f"TimeoutError: unrelated\n{report}", WAIT_TIMEOUT) == [leak]


def fails_as_expected(case: str, expected: str) -> bool:
    code, told, text = scenarios(case)
    failed = told in (["FAILED"], ["FAILED", "ERROR"])
    errors = failure_lines(text, expected)
    print(f"exit {code}, {told} for {case}\n{TOTAL.findall(text)}")
    print("\n".join(errors[:8]))
    good = code == 1 and failed and any(re.search(expected, line) for line in errors)
    if not good:
        print(text)
    return good


def main() -> int:
    test_callback_timeout()
    original = RUN.read_bytes()
    wrong = [] if passed() else ["control"]
    for number, cut in enumerate(CUTS, 1):
        print(f"\n##### CUT {number}: {cut.name}")
        good = fails(cut, original)
        print(f"=> {'fails as the card says' if good else 'WRONG'}")
        wrong += [] if good else [cut.name]
    print()
    verify(original)
    wrong += [] if passed() else ["control after the cuts"]
    verify(original)
    print(f"\n{len(CUTS)} cuts, wrong: {wrong}")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())

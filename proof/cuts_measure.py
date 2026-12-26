import difflib
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import NamedTuple

FOLDER = Path("src/ritmelli/ports/win_volume")
RUN, COM = FOLDER / "run.py", FOLDER / "com.py"
FAKES = FOLDER / "run_test.py"
TESTS = [f"{FOLDER.as_posix()}/{name}" for name in ("mic_mute_test.py", "run_test.py")]
SCENARIO = re.compile(r"^\S+::(\w+) (PASSED|FAILED|ERROR|SKIPPED)", re.M)
HELD = "test_the_mute_windows_holds_is_read_until_the_microphone_leaves"
BUS = "test_the_mute_is_read_only_on_a_bus_of_known_delay"
SAME = "test_no_mute_is_read_while_two_microphones_have_the_target"
FAILS = "test_a_lookup_windows_fails_finds_no_mute_and_the_next_one_does"
PROGRAM = "test_an_error_of_the_program_is_not_taken_for_one_of_windows"
TEXT = "test_a_text_that_cannot_be_read_still_goes_back_to_windows"
LISTS = "test_core_audio_lists_leave_no_pointer"
EMPTY = "test_a_name_windows_leaves_empty_reads_as_empty_text"
LISTED = "    active = _active(_enumerator(), CAPTURE)\n"
FOUND = "    found = [device for device in active if target_of(_guid(device)) == target]\n"
ONE = "    if len(found) != 1 or _text(found[0], core_audio().bus) not in TIMED_BUSES:\n"
LOOKUP = "        endpoint = _unless_windows_fails(lambda: _timed_endpoint(target))\n"
CAUGHT = "    except (COMError, OSError):\n"
CALL = "        result: int = ctypes.windll.ole32.CoInitializeEx(None, MTA)\n"
GUID = """    try:
        return ctypes.wstring_at(endpoint).rpartition(".")[2]
    finally:
        ctypes.windll.ole32.CoTaskMemFree(endpoint)
"""
GUID_CUT = """    guid = ctypes.wstring_at(endpoint).rpartition(".")[2]
    ctypes.windll.ole32.CoTaskMemFree(endpoint)
    return guid
"""
NAME = """    try:
        text: str | None = value.text
    finally:
        ctypes.windll.ole32.PropVariantClear(ctypes.byref(value))
"""
NAME_CUT = """    text: str | None = value.text
    ctypes.windll.ole32.PropVariantClear(ctypes.byref(value))
"""


class Cut(NamedTuple):
    name: str
    changes: list[tuple[str, str]]
    scenario: str
    seen: str
    file: Path = RUN
    local: str = ""
    also: tuple[str, ...] = ()


CUTS = [
    Cut(
        "take out the SetMute line",
        [('        STDMETHOD(HRESULT, "SetMute"),\n', "")],
        HELD,
        r"assert False is True",
    ),
    Cut(
        "len(found) != 1 into not found",
        [("len(found) != 1", "not found")],
        SAME,
        r"assert <function .* is None",
        local=r"^bus += 'USB'",
    ),
    Cut(
        "the check of the bus into the list, before the count",
        [
            (
                FOUND,
                "    found = [\n"
                "        device\n"
                "        for device in active\n"
                "        if target_of(_guid(device)) == target\n"
                "        and _text(device, core_audio().bus) in TIMED_BUSES\n"
                "    ]\n",
            ),
            (ONE, "    if len(found) != 1:\n"),
        ],
        SAME,
        r"assert <function .* is None",
        local=r"^bus += 'ROOT'",
    ),
    Cut(
        "take out the check of the bus",
        [(" or _text(found[0], core_audio().bus) not in TIMED_BUSES", "")],
        BUS,
        r"'ROOT'",
    ),
    Cut(
        "ACTIVE = 1 into ACTIVE = 15",
        [("ACTIVE = 1\n", "ACTIVE = 15\n")],
        HELD,
        r"assert None is not None",
    ),
    Cut(
        "bool(endpoint.GetMute()) into endpoint.GetMute()",
        [("bool(endpoint.GetMute())", "endpoint.GetMute()")],
        HELD,
        r"assert 1 is True",
    ),
    Cut(
        "enter_com() to the first line of MicMute.of",
        [
            ("    enter_com()\n" + LISTED, LISTED),
            (LOOKUP, "        enter_com()\n" + LOOKUP),
        ],
        FAILS,
        r"OSError",
    ),
    Cut(
        "enter_com() under the line that lists the microphones",
        [("    enter_com()\n" + LISTED, LISTED + "    enter_com()\n")],
        FAILS,
        r"At index 0 diff: 'create' != 'enter'",
    ),
    Cut(
        "except (COMError, OSError) into except COMError",
        [(CAUGHT, "    except COMError:\n")],
        FAILS,
        r"OSError",
    ),
    Cut(
        "except (COMError, OSError) into except Exception",
        [(CAUGHT, "    except Exception:\n")],
        PROGRAM,
        r"DID NOT RAISE.*TypeError",
    ),
    Cut(
        "_guid frees the id with no finally",
        [(GUID, GUID_CUT)],
        TEXT,
        r"Right contains one more item: 'free \{0\.0\.1\.00000000\}\.\{5D2A-A1\}'",
    ),
    Cut(
        "_text clears the name with no finally",
        [(NAME, NAME_CUT)],
        TEXT,
        r"assert \[\] == \['clear 31'\]",
    ),
    Cut(
        "com.py: _entered.mode = MTA before CoInitializeEx",
        [(CALL, "        _entered.mode = MTA\n" + CALL)],
        FAILS,
        r"At index 0 diff: 'create' != 'enter'",
        COM,
    ),
    Cut(
        "_control(found[0]) into _control(active[0])",
        [("return _control(found[0])", "return _control(active[0])")],
        HELD,
        r"assert False is True",
    ),
    Cut(
        "run_test.py: the fake gives a text and does not set its type",
        [("    if not failure:\n        value[0].head = VT_LPWSTR\n", "")],
        TEXT,
        r"assert \['clear 0'\] == \['clear 31'\]",
        FAKES,
        also=(LISTS, EMPTY),
    ),
]


def scenarios(*options: str) -> tuple[int, dict[str, str], str]:
    done = subprocess.run(
        ["uv", "run", "pytest", "-v", *options, *TESTS],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        env=os.environ | {"PYTHONDONTWRITEBYTECODE": "1"},
        timeout=120,
    )
    text = done.stdout.decode("utf-8", "replace").replace("\r", "")
    return done.returncode, dict(SCENARIO.findall(text)), text


def passed() -> bool:
    code, told, text = scenarios()
    good = code == 0 and len(told) == 9 and set(told.values()) == {"PASSED"}
    print(f"CONTROL: exit {code}, {len(told)} scenarios, {sorted(told.values())}")
    print(text.splitlines()[-1])
    if not good:
        print(text)
    return good


def fails(cut: Cut) -> bool:
    source = cut.file.read_bytes().decode()
    left = source
    for old, new in cut.changes:
        if left.count(old) != 1:
            print(f"the text to cut is there {left.count(old)} times: {old!r}")
            return False
        left = left.replace(old, new)
    lines = source.splitlines(), left.splitlines()
    print("\n".join(difflib.unified_diff(*lines, "a", "b", n=1, lineterm="")))
    cut.file.write_bytes(left.encode())
    try:
        code, told, text = scenarios()
        local = scenarios("-l")[2] if cut.local else ""
    finally:
        cut.file.write_bytes(source.encode())
    failed = [each for each, result in told.items() if result != "PASSED"]
    errors = [line for line in text.splitlines() if re.match(r"E  |>  ", line)]
    print("\n".join(errors[:30]))
    print(f"exit {code}, {len(told)} scenarios, failed: {failed}")
    print(text.splitlines()[-1])
    seen = [line for line in errors if re.search(cut.seen, line)]
    where = re.findall(cut.local, local, re.M) if cut.local else ["not asked"]
    print(f"seen: {seen[:2]}\nlocals of the failure: {where}")
    good = code == 1 and len(told) == 9 and {cut.scenario, *cut.also} <= {*failed}
    good = good and bool(seen) and bool(where)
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

import difflib
import os
import re
import subprocess
import sys
from pathlib import Path

RUN = Path("src/ritmelli/ports/win_volume/run.py")
TESTS = "src/ritmelli/ports/win_volume/mic_mute_test.py"
SCENARIO = re.compile(r"^\S+::(\w+) (PASSED|FAILED|ERROR|SKIPPED)", re.M)
HELD = "test_the_mute_windows_holds_is_read_until_the_microphone_leaves"
UNDONE = "test_a_mute_undone_between_two_reads_is_read_once"
BUS = "test_the_mute_is_read_only_on_a_bus_of_known_delay"
LEFT = "test_the_mute_of_a_microphone_that_left_is_not_read_until_it_is_back"
LISTED = "\n                and _text(device, core_audio().bus) in TIMED_BUSES"
SEEN = "            last, seen = seen, mutes.count\n"
GUARDED = (
    "            with suppress(COMError):\n"
    "                endpoint.UnregisterControlChangeNotify(listener)\n"
)
CALL = "            endpoint.UnregisterControlChangeNotify(listener)\n"
CUTS = [
    (
        "take out the SetMute line",
        '        STDMETHOD(HRESULT, "SetMute"),\n',
        "",
        HELD,
        r"\['RegisterControlChangeNotify', 'SetMute'",
    ),
    ("count += 1 into pass", "self.count += 1", "pass", UNDONE, r"\(False, False\)"),
    (
        "count += 1 into count = 1",
        "self.count += 1",
        "self.count = 1",
        UNDONE,
        r"\(False, False\)",
    ),
    (
        "return True before the line that moves seen",
        SEEN,
        "            if now:\n                return True\n" + SEEN,
        HELD,
        r"\(\(True, True\), True\)",
    ),
    ("take out the list of buses", LISTED, "", BUS, r"'ROOT'"),
    ("take out the suppress, keep its call", GUARDED, CALL, LEFT, r"COMError"),
]


def scenarios() -> tuple[int, dict[str, str], str]:
    done = subprocess.run(
        ["uv", "run", "pytest", "-v", TESTS],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        env=os.environ | {"PYTHONDONTWRITEBYTECODE": "1"},
        timeout=300,
    )
    text = done.stdout.decode("utf-8", "replace").replace("\r", "")
    return done.returncode, dict(SCENARIO.findall(text)), text


def main() -> int:
    source = RUN.read_bytes().decode()
    wrong = 0
    code, told, text = scenarios()
    good = code == 0 and len(told) == 6 and set(told.values()) == {"PASSED"}
    print(f"CONTROL no cut: exit {code}, {told}\n=> {'ok' if good else 'WRONG'}")
    if not good:
        print(text)
        wrong += 1
    for number, (name, old, new, scenario, seen) in enumerate(CUTS, 1):
        print(f"\n##### CUT {number}: {name}")
        if source.count(old) != 1:
            print(f"=> WRONG: the text to cut is there {source.count(old)} times")
            wrong += 1
            continue
        cut = source.replace(old, new)
        diff = difflib.unified_diff(source.splitlines(), cut.splitlines(), "a", "b", n=1)
        print("\n".join(diff))
        RUN.write_bytes(cut.encode())
        try:
            code, told, text = scenarios()
        finally:
            RUN.write_bytes(source.encode())
        failed = [each for each, result in told.items() if result != "PASSED"]
        errors = [line for line in text.splitlines() if re.match(r"E  |>  ", line)]
        print("\n".join(errors[:24]))
        print(f"exit {code}, {len(told)} scenarios, failed: {failed}")
        good = (
            code == 1
            and len(told) == 6
            and scenario in failed
            and any(re.search(seen, line) for line in errors)
        )
        print(f"=> {'fails as the card says' if good else 'WRONG'}")
        if not good:
            print(text)
            wrong += 1
    code, told, _ = scenarios()
    print(f"\nCONTROL restored: exit {code}, {sorted(told.values())}")
    wrong += code != 0
    print(f"\n{len(CUTS)} cuts, {wrong} wrong")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())

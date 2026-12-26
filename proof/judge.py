import json
import re
import sys
from pathlib import Path

SECRET = "Microfone Secreto (USB)"
ABSENT = f"Couldn't find the device \"{SECRET}\". Check that it's connected."
OUT = Path(sys.argv[2])
failed = []


def expect(name, holds):
    print(f"{'ok  ' if holds else 'FAIL'} {name}")
    if not holds:
        failed.append(name)


def read(name):
    return (OUT / name).read_text("utf-8")


def faults(text):
    lines = [each for each in text.splitlines() if each.startswith("fault ")]
    return [json.loads(each.removeprefix("fault ")) for each in lines]


def shown(record):
    ours = [each for each in record["fault"]["frames"] if each["ours"]][-1:]
    last = record["fault"]["frames"][-1:]
    return {
        "where": record["where"],
        "opens": record["opens"],
        "type": record["fault"]["type"],
        "last of ours": ours,
        "last": last,
        "more": record.get("more"),
    }


if sys.argv[1] == "same":
    base, head = read("base.out"), read("head.out")
    print("--- stdout of the base\n" + base)
    print("--- stderr of the base\n" + read("base.err"))
    print("--- stderr of the head\n" + read("head.err"))
    expect("the stdout is the same, letter by letter", base == head)
    expect("the absent microphone, twice", base.count(ABSENT) == 2)
    no_mic = "Windows has no microphone that is not a virtual cable."
    expect("only a virtual cable, twice", base.count(no_mic) == 2)
    expect("four checks not done", base.count("devices: not checked (") == 4)
    masked = [
        re.sub(r"(File \"[^\"]+\", line )\d+", r"\1N", read(f"{side}.err"))
        for side in ("base", "head")
    ]
    expect("the stderr is the same but for the line numbers", masked[0] == masked[1])
    expect("it has the traceback of the model", "open_downbeat" in masked[0])
    told = faults(read("told.err"))
    print("--- records of the head, with a destination")
    for record in told:
        print(json.dumps(shown(record)))
    expect("the stdout with a destination is the same", read("told.out") == base)
    expect("the name is in no record", SECRET not in json.dumps(told))
    places = {record["where"] for record in told}
    wanted = {"devices_at_start", "open_devices", "check_devices", "downbeat"}
    expect("the places told", places == wanted)
    closed = [r["opens"] for r in told if r["fault"]["type"] == "NoDevice"]
    expect("a device that is not there opens no report", closed == [False] * 4)
    others = [r["opens"] for r in told if r["fault"]["type"] != "NoDevice"]
    expect("every other one opens", all(others) and bool(others))
else:
    base_out, base_err = read("real_base.out"), read("real_base.err")
    out, err = read("real_head.out"), read("real_head.err")
    print("--- stdout of the base\n" + base_out)
    print("--- stderr of the base\n" + base_err)
    print("--- stdout of the head\n" + out)
    print("--- stderr of the head\n" + err)
    said = [each for each in out.splitlines() if "DevicesNotOpened(" in each]
    before = [each for each in base_out.splitlines() if "DevicesNotOpened(" in each]
    expect("one DevicesNotOpened, the same as on the base", said == before != [])
    told = [each for each in faults(err) if each["where"] == "devices_at_start"]
    expect("the base told none", faults(base_err) == [])
    expect("one record in all, of devices_at_start", len(told) == len(faults(err)) == 1)
    expect("no name of the device in the stderr", SECRET not in err)
    if told:
        record = shown(told[0])
        print(json.dumps(record))
        frame = record["last of ours"][0]
        expect("a line in wasapi.py", frame["file"] == "ports/sound_device/wasapi.py")
        if "Windows WASAPI" in out:
            print("which of the two: WASAPI is listed, so the device is not found")
            expect("the text of today", repr(ABSENT) in said[0])
            expect("opens is false", record["opens"] is False)
        else:
            print("which of the two: no WASAPI, so the next() of open_devices raises")
            expect("opens is true", record["opens"] is True)
            expect("the next()", record["type"] == "StopIteration")
    again = faults(read("again.err"))
    print("--- the start, then open_devices, then 7 s of the watch\n" + read("again.out"))
    for record in again:
        print(json.dumps(shown(record)))
    expect("open_devices tells its own record", "open_devices" in {r["where"] for r in again})
    expect("open_devices posts DevicesFailed", "event: DevicesFailed(" in read("again.out"))
    expect("no name of the device there", SECRET not in read("again.err"))

sys.exit(bool(failed))

import re
import sys
from pathlib import Path

from ritmelli.ports.win_volume import com, mic_mute_test, run, volume_test

KITS = Path("C:/Program Files (x86)/Windows Kits/10/Include")


def declared(text: str, name: str) -> tuple[str, list[str], str]:
    pattern = rf'MIDL_INTERFACE\("([^"]+)"\)\s+{name}\s*:\s*public IUnknown\s*\{{(.*?)\n\s*\}};'
    found = re.search(pattern, text, re.S)
    assert found is not None, name
    iid, body = found.groups()
    return f"{{{iid.upper()}}}", re.findall(r"STDMETHODCALLTYPE\s+(\w+)\s*\(", body), body


def main() -> int:
    com.enter_com()
    volume = run.core_audio().IAudioEndpointVolume
    headers = sorted(KITS.glob("*/um/endpointvolume.h"))
    assert headers, "no Windows SDK"
    wrong = 0

    def same(what: str, code: object, sdk: object) -> None:
        nonlocal wrong
        equal = code == sdk
        wrong += not equal
        print(f"[{'same' if equal else 'DIFFERENT'}] {what}\n  code: {code}\n  sdk:  {sdk}")

    for header in headers:
        print(f"\n##### {header}")
        iid, methods, body = declared(
            header.read_text("utf-8", "replace"), "IAudioEndpointVolume"
        )
        upto = methods[: methods.index("GetMute") + 1]
        same("id of the interface", str(volume._iid_), iid)
        same("methods up to GetMute, in order", [m.name for m in volume._methods_], upto)
        same("whole table of mic_mute_test.py", list(mic_mute_test.SDK_TABLE), methods)
        same("table of volume_test.py", volume_test.SDK_ORDER, upto)
        same("id in volume_test.py", volume_test.VOLUME, iid)
        mute = re.search(r"GetMute\(.*?= 0;", body, re.S)
        assert mute is not None
        print(" ".join(mute[0].split()))
        same("GetMute gives one BOOL", len(re.findall(r"BOOL \*", mute[0])), 1)
        print(f"  code: {volume._methods_[-1]}")
    print(f"\n{len(headers)} headers, {wrong} differences")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())

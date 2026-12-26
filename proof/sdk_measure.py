import ctypes
import re
import sys
from pathlib import Path

from ritmelli.ports.win_volume import com, mic_mute_test, run

KITS = Path("C:/Program Files (x86)/Windows Kits/10/Include")
TYPES = {"GUID": 16, "BOOL": ctypes.sizeof(ctypes.c_int)}


def declared(text: str, name: str) -> tuple[str, list[str], str]:
    pattern = rf'MIDL_INTERFACE\("([^"]+)"\)\s+{name}\s*:\s*public IUnknown\s*\{{(.*?)\n\s*\}};'
    found = re.search(pattern, text, re.S)
    assert found is not None, name
    iid, body = found.groups()
    return f"{{{iid.upper()}}}", re.findall(r"STDMETHODCALLTYPE\s+(\w+)\s*\(", body), body


def main() -> int:
    com.enter_com()
    audio = run.core_audio()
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
        text = header.read_text("utf-8", "replace")
        iid, methods, body = declared(text, "IAudioEndpointVolume")
        ours = [m.name for m in audio.IAudioEndpointVolume._methods_]
        upto = methods[: methods.index("GetMute") + 1]
        same("id of IAudioEndpointVolume", str(audio.IAudioEndpointVolume._iid_), iid)
        same("methods up to GetMute, in order", ours, upto)
        same("whole table of the test", list(mic_mute_test.SDK_TABLE), methods)
        print(re.search(r"GetMute\(.*?= 0;", body, re.S)[0])
        iid, methods, body = declared(text, "IAudioEndpointVolumeCallback")
        callback = audio.IAudioEndpointVolumeCallback
        same("id of the callback", str(callback._iid_), iid)
        same("id of the callback in the test", mic_mute_test.CALLBACK, iid)
        same("methods of the callback", [m.name for m in callback._methods_], methods)
        print(re.search(r"OnNotify\(.*?= 0;", body, re.S)[0])
        struct = re.search(
            r"typedef struct AUDIO_VOLUME_NOTIFICATION_DATA\s*\{.*?\}[^;]*;", text, re.S
        )
        assert struct is not None
        print(struct[0])
        fields = re.findall(r"^\s*(\w+)\s+(\w+)(?:\[.*?\])?\s*;", struct[0], re.M)
        sizes = [TYPES[kind] for kind, _ in fields[:2]]
        notification = callback._methods_[0].argtypes[0]._type_
        offsets = [
            (getattr(notification, name).offset, ctypes.sizeof(kind))
            for name, kind in notification._fields_
        ]
        print(f"fields of the code: {[(n, k.__name__) for n, k in notification._fields_]}")
        same("offset and size of the first two fields", offsets, [(0, sizes[0]), (sizes[0], sizes[1])])
        same("the first two fields", [name for _, name in fields[:2]], ["guidEventContext", "bMuted"])
        named = [name for name, _ in mic_mute_test.Notification._fields_]
        same("all the fields of the test", named, [name for _, name in fields])
    print(f"\n{len(headers)} headers, {wrong} differences")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())

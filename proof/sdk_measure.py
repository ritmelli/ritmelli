import re
import sys
from ctypes import c_float, c_int, c_ubyte, c_uint
from pathlib import Path

from ritmelli.ports.win_volume import com, mic_mute_test, run

KITS = Path("C:/Program Files (x86)/Windows Kits/10/Include")
TYPES = {"GUID": c_ubyte * 16, "BOOL": c_int, "float": c_float, "FLOAT": c_float}
TYPES |= {"UINT": c_uint}


def declared(text: str, name: str) -> tuple[str, dict[str, str]]:
    pattern = rf'MIDL_INTERFACE\("([^"]+)"\)\s+{name}\s*:\s*public IUnknown\s*\{{(.*?)\n\s*\}};'
    found = re.search(pattern, text, re.S)
    assert found is not None, name
    methods = re.findall(r"STDMETHODCALLTYPE\s+(\w+)\s*\((.*?)\)\s*=\s*0;", found[2], re.S)
    notes = r"/\*.*?\*/|\b_\w+"
    taken = {name: " ".join(re.sub(notes, "", args).split()) for name, args in methods}
    return f"{{{found[1].upper()}}}", taken


def main() -> int:
    com.enter_com()
    code = run.core_audio()
    volume, callback = code.IAudioEndpointVolume, code.IAudioEndpointVolumeCallback
    test = mic_mute_test.sdk_volume()
    headers = [Path(each) for each in sys.argv[1:]] or sorted(
        KITS.glob("*/um/endpointvolume.h")
    )
    assert headers, "no Windows SDK"
    wrong = 0

    def same(what: str, ours: object, sdk: object) -> None:
        nonlocal wrong
        wrong += ours != sdk
        print(f"[{'same' if ours == sdk else 'DIFFERENT'}] {what}\n  ours: {ours}\n  sdk:  {sdk}")

    for header in headers:
        print(f"\n##### {header}")
        text = header.read_text("utf-8", "replace")
        iid, methods = declared(text, "IAudioEndpointVolumeCallback")
        same("id of the callback, in the code", str(callback._iid_), iid)
        same("id of the callback, in the test", mic_mute_test.CALLBACK, iid)
        same("methods of the callback", [m.name for m in callback._methods_], list(methods))
        takes = re.fullmatch(r"(?:P(\w+)|(\w+) \*) ?pNotify", methods["OnNotify"])
        assert takes is not None, methods
        data = takes[1] or takes[2]
        same("what OnNotify takes", "AUDIO_VOLUME_NOTIFICATION_DATA", data)
        body = re.search(rf"struct {data}\s*\{{(.*?)\}}", text, re.S)
        assert body is not None
        sdk = re.findall(r"(\w+)\s+(\w+)\s*(?:\[\s*(\d+)\s*\])?;", body[1])
        fields = [(name, TYPES[kind] * int(n) if n else TYPES[kind]) for kind, name, n in sdk]
        same("data of the test", mic_mute_test.Notification._fields_, fields)
        muted = callback._methods_[0].argtypes[0]._type_.muted
        held = getattr(mic_mute_test.Notification, sdk[1][1])
        same("place of the mute", (sdk[1][1], muted.offset, muted.size), ("bMuted", held.offset, held.size))
        volume_id, methods = declared(text, "IAudioEndpointVolume")
        same("endpoint ID in the port", str(volume._iid_), volume_id)
        same("endpoint ID in the test", str(test._iid_), volume_id)
        same("listener pointer type", code.Listener.__com_interface__, callback)
        activate = code.IMMDevice._methods_[0]
        same("method returning the endpoint", activate.name, "Activate")
        same("interface requested by the port", activate.argtypes[-1]._type_.__com_interface__, volume)
        same("methods up to GetMute", [m.name for m in volume._methods_], list(methods)[:13])
        same("whole table of the test", list(mic_mute_test.SDK_TABLE), list(methods))
        for place, name in enumerate(mic_mute_test.SDK_TABLE[:2]):
            same(f"{name} takes", methods[name].split()[0], "IAudioEndpointVolumeCallback")
            same("  in the code", volume._methods_[place].argtypes[0].__com_interface__, callback)
            same("  in the test", str(test._methods_[place].argtypes[0].__com_interface__._iid_), iid)
    print(f"\n{len(headers)} headers, {wrong} differences")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())

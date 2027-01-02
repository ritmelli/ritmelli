import re
import sys
from ctypes import c_float, c_int, c_uint
from pathlib import Path

from ritmelli.ports.win_volume import com, mic_mute_test, run

KITS = Path("C:/Program Files (x86)/Windows Kits/10/Include")
NAME = "IAudioEndpointVolumeCallback"


def main() -> int:
    com.enter_com()
    from comtypes import GUID

    types = {"GUID": GUID, "BOOL": c_int, "FLOAT": c_float, "float": c_float, "UINT": c_uint}
    code = run.core_audio()
    notification = code.IAudioEndpointVolumeCallback._methods_[0].argtypes[0]._type_
    fake, callback = mic_mute_test.sdk_callback()
    headers = [Path(each) for each in sys.argv[1:]] or sorted(KITS.glob("*/um/endpointvolume.h"))
    assert headers, "no Windows SDK"
    wrong = 0

    def same(what: str, ours: object, sdk: object) -> None:
        nonlocal wrong
        wrong += ours != sdk
        print(f"[{'same' if ours == sdk else 'DIFFERENT'}] {what}: {ours} | {sdk}")

    for header in headers:
        print(f"##### {header.name} of {header.parent.parent.name}")
        text = header.read_text("utf-8", "replace").replace("WINBOOL", "BOOL")
        found = re.search(rf'MIDL_INTERFACE\("([^"]+)"\)\s+{NAME}\s*:\s*public IUnknown\s*\{{(.*?)\}};', text, re.S)
        struct = re.search(r"struct AUDIO_VOLUME_NOTIFICATION_DATA\s*\{(.*?)\}", text, re.S)
        assert found and struct
        iid, methods = f"{{{found[1].upper()}}}", re.findall(r"STDMETHODCALLTYPE\s+(\w+)\s*\(", found[2])
        same("id of the listener", str(code.IAudioEndpointVolumeCallback._iid_), iid)
        same("id in the test", str(callback._iid_), iid)
        same("its methods", [each.name for each in code.IAudioEndpointVolumeCallback._methods_], methods)
        fields = re.findall(r"(\w+)\s+\w+\s*(?:\[\s*(\d+)\s*\])?;", struct[1])
        whole = [types[kind] * int(size) if size else types[kind] for kind, size in fields]
        same("the notification, as far as the code reads it", [kind for _, kind in notification._fields_], whole[:2])
        same("the whole notification of the test", [kind for _, kind in fake._fields_], whole)
        taken = re.findall(r"(\w*egisterControlChangeNotify)\s*\(\s*(?:/\*.*?\*/\s*|_In_\s*)*(\w+)\s*\*\s*\w+\s*\)\s*= 0", text, re.S)
        ours = [(each.name, each.argtypes[0].__com_interface__.__name__) for each in code.IAudioEndpointVolume._methods_[:2]]
        same("what takes the listener", ours, taken[:2])
    print(f"{len(headers)} headers, {wrong} differences")
    return int(bool(wrong))


if __name__ == "__main__":
    sys.exit(main())

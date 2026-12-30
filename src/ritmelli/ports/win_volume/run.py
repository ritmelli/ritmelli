import ctypes
import sys
from collections import deque
from collections.abc import Callable
from ctypes import (
    POINTER,
    Structure,
    c_float,
    c_int,
    c_uint,
    c_uint64,
    c_void_p,
    c_wchar_p,
)
from functools import cache
from itertools import pairwise
from threading import Event, Thread, get_ident, local
from types import SimpleNamespace
from typing import Any, ClassVar, NamedTuple

from ritmelli.audio.ring import target_of
from ritmelli.kernel import Emit, runs
from ritmelli.ports.win_volume.com import enter_com
from ritmelli.ports.win_volume.effects import MicVolumeRead, SetMicVolume
from ritmelli.ports.win_volume.tuning import MIC_VOLUME_S

RENDER = 0
CAPTURE = 1
ACTIVE = 1
MULTIMEDIA = 1
READ = 0
ALL_CONTEXTS = 23
ENUMERATOR = "{BCDE0395-E52F-467C-8E3D-C4579291692E}"
TIMED_BUSES = (
    "HDAUDIO",
    "USB",
    "TUSBAUDIO_ENUM",
    "BTHENUM",
    "BTHHFENUM",
)


class Devices(NamedTuple):
    inputs: tuple[str, ...]
    outputs: tuple[str, ...]
    default_input: str | None
    default_output: str | None


_asked: deque[float] | None = None
_here = local()


@runs(SetMicVolume, rail="devices")
def set_mic_volume(effect: SetMicVolume, _emit: Emit, /) -> None:
    if _asked is None:
        raise RuntimeError("the sound is not started")
    _asked.append(effect.level)


@cache
def core_audio() -> SimpleNamespace:
    from ctypes import HRESULT

    from comtypes import COMMETHOD, GUID, STDMETHOD, COMObject, IUnknown

    class PropertyKey(Structure):
        _fields_ = [("fmtid", GUID), ("pid", c_uint)]

    class PropVariant(Structure):
        _fields_ = [("head", c_uint64), ("text", c_wchar_p), ("tail", c_void_p)]

    class Notification(Structure):
        _fields_ = [("context", GUID), ("muted", c_int)]

    made: dict[str, Any] = {}

    def interface(name: str, iid: str, *methods: Any) -> type[Any]:
        made[name] = type(name, (IUnknown,), {"_iid_": GUID(iid), "_methods_": methods})
        return made[name]

    def method(name: str, *takes: type[Any], gives: type[Any]) -> Any:
        taken: list[tuple[list[str], type[Any]]] = [([], each) for each in takes]
        return COMMETHOD([], HRESULT, name, *taken, (["out"], POINTER(gives)))

    store = interface(
        "IPropertyStore",
        "{886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99}",
        STDMETHOD(HRESULT, "GetCount"),
        STDMETHOD(HRESULT, "GetAt"),
        method("GetValue", POINTER(PropertyKey), gives=PropVariant),
    )
    device = interface(
        "IMMDevice",
        "{D666063F-1587-4E43-81F1-B948E807363F}",
        method("Activate", POINTER(GUID), c_uint, c_void_p, gives=POINTER(IUnknown)),
        method("OpenPropertyStore", c_uint, gives=POINTER(store)),
        method("GetId", gives=c_void_p),
    )
    collection = interface(
        "IMMDeviceCollection",
        "{0BD7A1BE-7A1A-44DB-8397-CC5392387B5E}",
        method("GetCount", gives=c_uint),
        method("Item", c_uint, gives=POINTER(device)),
    )
    interface(
        "IMMDeviceEnumerator",
        "{A95664D2-9614-4F35-A746-DE8DB63617E6}",
        method("EnumAudioEndpoints", c_uint, c_uint, gives=POINTER(collection)),
        method("GetDefaultAudioEndpoint", c_uint, c_uint, gives=POINTER(device)),
    )
    callback = interface(
        "IAudioEndpointVolumeCallback",
        "{657804FA-D6AD-4496-8A60-352752AF4F89}",
        COMMETHOD([], HRESULT, "OnNotify", ([], POINTER(Notification))),
    )
    interface(
        "IAudioEndpointVolume",
        "{5CDF2C82-841E-4546-9722-0CF74078229A}",
        STDMETHOD(HRESULT, "RegisterControlChangeNotify", [POINTER(callback)]),
        STDMETHOD(HRESULT, "UnregisterControlChangeNotify", [POINTER(callback)]),
        STDMETHOD(HRESULT, "GetChannelCount"),
        STDMETHOD(HRESULT, "SetMasterVolumeLevel"),
        STDMETHOD(HRESULT, "SetMasterVolumeLevelScalar", [c_float, POINTER(GUID)]),
        STDMETHOD(HRESULT, "GetMasterVolumeLevel"),
        method("GetMasterVolumeLevelScalar", gives=c_float),
        STDMETHOD(HRESULT, "SetChannelVolumeLevel"),
        STDMETHOD(HRESULT, "SetChannelVolumeLevelScalar"),
        STDMETHOD(HRESULT, "GetChannelVolumeLevel"),
        STDMETHOD(HRESULT, "GetChannelVolumeLevelScalar"),
        STDMETHOD(HRESULT, "SetMute"),
        method("GetMute", gives=c_int),
    )

    class MuteNotifications(COMObject):
        _com_interfaces_: ClassVar[list[Any]] = [callback]

        def __init__(self) -> None:
            self.states = deque[int]()

        def OnNotify(self, notification: Any) -> None:
            self.states.append(notification[0].muted)

    described = GUID("{A45C254E-DF1C-4EFD-8020-67D146A850E0}")
    return SimpleNamespace(
        **made,
        MuteNotifications=MuteNotifications,
        friendly_name=PropertyKey(described, 14),
        bus=PropertyKey(described, 24),
    )


def _enumerator() -> Any:
    from comtypes import GUID, CoCreateInstance

    return CoCreateInstance(GUID(ENUMERATOR), core_audio().IMMDeviceEnumerator)


def _text(device: Any, key: Any) -> str:
    value = device.OpenPropertyStore(READ).GetValue(key)
    try:
        text: str | None = value.text
    finally:
        ctypes.windll.ole32.PropVariantClear(ctypes.byref(value))
    return text or ""


def _name(device: Any) -> str:
    return _text(device, core_audio().friendly_name)


def _guid(device: Any) -> str:
    endpoint = c_void_p(device.GetId())
    try:
        return ctypes.wstring_at(endpoint).rpartition(".")[2]
    finally:
        ctypes.windll.ole32.CoTaskMemFree(endpoint)


def _active(enumerator: Any, flow: int) -> list[Any]:
    found = enumerator.EnumAudioEndpoints(flow, ACTIVE)
    return [found.Item(index) for index in range(found.GetCount())]


def _default(enumerator: Any, flow: int) -> str | None:
    from _ctypes import COMError

    try:
        name = _name(enumerator.GetDefaultAudioEndpoint(flow, MULTIMEDIA))
    except COMError:
        return None
    return name


def _devices(enumerator: Any) -> Devices:
    return Devices(
        inputs=tuple(map(_name, _active(enumerator, CAPTURE))),
        outputs=tuple(map(_name, _active(enumerator, RENDER))),
        default_input=_default(enumerator, CAPTURE),
        default_output=_default(enumerator, RENDER),
    )


def _capture_names(enumerator: Any) -> dict[str, str]:
    return {
        _guid(device).lower(): _name(device) for device in _active(enumerator, CAPTURE)
    }


def devices() -> Devices:
    enter_com()
    return _devices(_enumerator())


def capture_names() -> dict[str, str]:
    enter_com()
    return _capture_names(_enumerator())


def _control(device: Any) -> Any:
    control = core_audio().IAudioEndpointVolume
    return device.Activate(control._iid_, ALL_CONTEXTS, None).QueryInterface(control)


def _endpoint(enumerator: Any, name: str) -> Any:
    named = [device for device in _active(enumerator, CAPTURE) if _name(device) == name]
    if not named:
        return None
    return _control(named[0])


def _unless_windows_fails[T](ask: Callable[[], T]) -> T | None:
    from _ctypes import COMError

    try:
        answer = ask()
    except (COMError, OSError):
        return None
    return answer


def _timed_endpoint(target: int) -> Any:
    enter_com()
    active = _active(_enumerator(), CAPTURE)
    found = [device for device in active if target_of(_guid(device)) == target]
    if len(found) != 1 or _text(found[0], core_audio().bus) not in TIMED_BUSES:
        return None
    return _control(found[0])


class _Listening:
    """The mute of one microphone, for the thread that looked it up. Windows tells each
    change on a thread of its own, which only queues it: the read does the rest."""

    def __init__(self, endpoint: Any) -> None:
        self._endpoint, self._notifications = endpoint, core_audio().MuteNotifications()
        self._muted = False
        endpoint.RegisterControlChangeNotify(self._notifications)
        self._thread = get_ident()

    def read(self) -> bool | None:
        if self._thread != get_ident():
            return None
        now = _unless_windows_fails(lambda: bool(self._endpoint.GetMute()))
        if now is None:
            return None
        waiting = self._notifications.states
        told: list[int] = [waiting.popleft() for _ in range(len(waiting))]
        began = any(b and not a for a, b in pairwise([self._muted, *told]))
        self._muted = [now, *told][-1]
        return now or began

    def end(self) -> None:
        """The pointer is emptied, because the last to drop it may be another thread:
        one that sampled the stack of a read. The exit of Python calls nothing: by then
        comtypes has left COM, and this may not be the thread that looked it up."""
        if sys.is_finalizing():
            return
        self._thread, endpoint = None, self._endpoint
        _unless_windows_fails(
            lambda: endpoint.UnregisterControlChangeNotify(self._notifications)
        )
        endpoint.Release()
        c_void_p.from_buffer(endpoint).value = None


class _Held(NamedTuple):
    """Only `_here` holds it, never a variable, which a sample of the stack would keep.
    So it goes in the thread that looked up, at its next lookup or as it ends."""

    listening: _Listening

    def __del__(self) -> None:
        self.listening.end()


def _listen(target: int) -> Callable[[], bool | None] | None:
    endpoint = _timed_endpoint(target)
    if endpoint is None:
        return None
    listening = _Listening(endpoint)
    _here.held = _Held(listening)
    return listening.read


class MicMute:
    def of(self, target: int) -> Callable[[], bool | None] | None:
        """What it gives says whether Windows mutes the microphone, or muted it since
        the last read. It gives None when Windows fails, in another thread, and after
        the next lookup of this one."""
        _here.held = None
        return _unless_windows_fails(lambda: _listen(target))


def start_volume(
    active_mic: Callable[[], str | None], post: Emit
) -> Callable[[], None]:
    global _asked
    asked = _asked = deque[float](maxlen=1)
    stopped = Event()

    def keep() -> None:
        from _ctypes import COMError

        enter_com()
        mic: str | None = None
        endpoint: Any = None
        seen: float | None = None
        waiting: float | None = None
        while not stopped.wait(MIC_VOLUME_S):
            now = active_mic()
            if now not in (mic, None):
                mic, endpoint, seen, waiting = now, None, None, None
            waiting = asked.popleft() if asked else waiting
            try:
                if now is None or endpoint is None:
                    endpoint = None if now is None else _endpoint(_enumerator(), now)
                if endpoint is None:
                    continue
                level, waiting = waiting, None
                if level is not None:
                    endpoint.SetMasterVolumeLevelScalar(level, None)
                read = endpoint.GetMasterVolumeLevelScalar()
            except COMError:
                endpoint = None
                continue
            if (read != seen or level is not None) and not asked:
                seen = read
                post(MicVolumeRead(read))

    thread = Thread(target=keep, daemon=True)
    thread.start()

    def stop() -> None:
        stopped.set()
        thread.join()

    return stop

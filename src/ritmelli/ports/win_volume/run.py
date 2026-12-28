import ctypes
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
from threading import Event, Thread, local
from types import SimpleNamespace
from typing import Any, ClassVar, NamedTuple
from weakref import finalize, ref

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

    class VolumeNotification(Structure):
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
    volume = interface("IAudioEndpointVolume", "{5CDF2C82-841E-4546-9722-0CF74078229A}")
    device = interface(
        "IMMDevice",
        "{D666063F-1587-4E43-81F1-B948E807363F}",
        method("Activate", POINTER(GUID), c_uint, c_void_p, gives=POINTER(volume)),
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
        COMMETHOD([], HRESULT, "OnNotify", ([], POINTER(VolumeNotification))),
    )
    volume._methods_ = (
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
        state = 0, True

        @staticmethod
        def after(state: tuple[int, bool], muted: int) -> tuple[int, bool]:
            mutes, unmuted = state
            return (mutes + unmuted, False) if muted else (mutes, True)

        def OnNotify(self, notification: Any) -> None:
            before = self.__dict__.setdefault("state", self.state)
            self.state = self.after(before, notification.contents.muted)

    described = GUID("{A45C254E-DF1C-4EFD-8020-67D146A850E0}")
    return SimpleNamespace(
        **made,
        MuteNotifications=MuteNotifications,
        Listener=POINTER(callback),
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
    return device.Activate(control._iid_, ALL_CONTEXTS, None)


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


class _Registration:
    def __init__(self, target: int) -> None:
        from _ctypes import CopyComPointer

        self.endpoint = _timed_endpoint(target)
        if self.endpoint is None:
            return
        audio, self._seen = core_audio(), None
        self._mutes, self._listener = audio.MuteNotifications(), audio.Listener()
        try:
            source = audio.Listener.from_param(self._mutes)
            CopyComPointer(source, ctypes.byref(self._listener))
            self.endpoint.RegisterControlChangeNotify(self._mutes)
        except BaseException:
            del self._listener, self.endpoint
            raise
        self.end = finalize(self, _unless_windows_fails, self._unregister)
        self.end.atexit = False
        self._on_exit = ref(_own.life, self.end)

    def _unregister(self) -> None:
        try:
            self.endpoint.UnregisterControlChangeNotify(self._mutes)
        finally:
            del self._listener, self.endpoint

    def muted(self) -> bool:
        last, mutes = self._seen, self._mutes
        before = mutes.__dict__.get("state")
        now, told = bool(self.endpoint.GetMute()), mutes.state
        if before is None:
            polled = mutes.__dict__.setdefault("state", mutes.after(told, now))
        else:
            polled = mutes.after(max(last, before) if last else before, now)
        self._seen = max(polled, told)
        return now or self._seen[0] > (last[0] if last else 0)


_own = local()


def _end_unread(asks: object) -> None:
    for (mute, read), ended in [*getattr(_own, "held", {}).items()]:
        if mute() is asks or not (mute() or read()):
            _own.held.pop((mute, read), ended).end()


class MicMute:
    def of(self, target: int) -> Callable[[], bool | None] | None:
        if not hasattr(_own, "held"):
            _own.held, _own.life = dict[Any, _Registration](), deque[None]()
        _end_unread(self)
        registration = _unless_windows_fails(lambda: _Registration(target))
        if registration is None or registration.endpoint is None:
            return None

        def muted() -> bool | None:
            _end_unread(key)
            asked = getattr(_own, "held", {}).get(key)
            return None if asked is None else _unless_windows_fails(asked.muted)

        key = ref(self, _end_unread), ref(muted, _end_unread)
        _own.held[key] = registration
        return muted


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

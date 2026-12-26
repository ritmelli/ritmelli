"""A stand-in for comtypes and the Windows DLLs, for Linux: it passes the calls as comtypes does."""
import _ctypes
import ctypes
import sys
import types
import uuid
from ctypes import POINTER, Structure, c_byte, c_long, c_void_p, pointer
from types import SimpleNamespace


class COMError(Exception):
    pass


class ReturnHRESULT(Exception):
    pass


class GUID(Structure):
    _fields_ = [("raw", c_byte * 16)]

    def __init__(self, text=None):
        if text:
            self.raw[:] = [b - 256 if b > 127 else b for b in uuid.UUID(text).bytes]

    def __str__(self):
        return "{" + str(uuid.UUID(bytes=bytes(b & 255 for b in self.raw))).upper() + "}"


class IUnknown(c_void_p):
    _iid_ = GUID("{00000000-0000-0000-C000-000000000046}")
    _methods_ = ()


def COMMETHOD(_flags, _result, name, *spec):
    takes = [each[1] for each in spec if "out" not in each[0]]
    gives = [each[1] for each in spec if "out" in each[0]]
    return SimpleNamespace(name=name, takes=takes, gives=gives[0] if gives else None)


def STDMETHOD(_result, name, takes=()):
    return SimpleNamespace(name=name, takes=list(takes), gives=None)


def passed(value, kind):
    if value is None:
        return None
    if hasattr(kind, "contents"):
        return pointer(value)
    return kind(value).value


class Pointer:
    def __init__(self, obj, interface):
        self._obj, self._interface = obj, interface
        obj._refs = getattr(obj, "_refs", 0) + 1
        COMObject._instances_[id(obj)] = obj

    def __del__(self):
        self._obj._refs -= 1
        if not self._obj._refs:
            COMObject._instances_.pop(id(self._obj), None)

    def QueryInterface(self, interface):
        return self._obj.QueryInterface(interface)

    def __getattr__(self, name):
        [method] = [m for m in self._interface._methods_ if m.name == name]
        obj = self._obj
        code = getattr(obj, f"{self._interface.__name__}_{name}", None) or getattr(obj, name)

        def call(*args):
            assert len(args) == len(method.takes), (name, args)
            given = [passed(a, k) for a, k in zip(args, method.takes)]
            low = code.__code__.co_varnames[1:2] == ("this",)
            out = method.gives._type_() if low and method.gives else None
            try:
                result = code(None, *given, *([pointer(out)] if out is not None else [])) if low else code(*given)
            except ReturnHRESULT as refused:
                raise COMError(*refused.args) from None
            if not low:
                return result
            if result:
                raise COMError(result)
            return getattr(out, "value", out)

        return call


class COMObject:
    _instances_ = {}
    _com_interfaces_ = []

    def QueryInterface(self, interface):
        if interface is not IUnknown and interface not in self._com_interfaces_:
            raise COMError(-2147467262, interface.__name__)
        return Pointer(self, interface)


kept = []


def duplicate(text, into):
    kept.append(ctypes.create_unicode_buffer(text))
    ctypes.cast(into, POINTER(c_void_p))[0] = ctypes.addressof(kept[-1])
    del kept[:-64]
    return 0


def create(*_):
    raise COMError(-2147221164, "no Core Audio here")


comtypes = types.ModuleType("comtypes")
for each in (GUID, IUnknown, COMMETHOD, STDMETHOD, COMObject, ReturnHRESULT, COMError):
    setattr(comtypes, each.__name__, each)
comtypes.CoCreateInstance = create
sys.modules["comtypes"] = comtypes
_ctypes.COMError = COMError
ctypes.HRESULT = c_long
ctypes.windll = SimpleNamespace(
    ole32=SimpleNamespace(CoInitializeEx=lambda *_: 0, PropVariantClear=lambda _: 0),
    shlwapi=SimpleNamespace(SHStrDupW=duplicate),
)

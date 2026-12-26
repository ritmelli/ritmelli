"""The silent device. After the audio restarted, a USB interface (a Behringer UMC
404HD, on the Thesycon TUSBAUDIO driver of many interfaces) opened with no error and
gave no frame, on any input or output, until its cable was pulled. So after each
restart every active device is opened and its frames counted. The silent ones go in
the registry, where the app looks again when it opens, and in the result the setup
shows on its last page.
"""

import contextlib
import sys
import threading
import time
from collections.abc import Collection
from dataclasses import dataclass
from typing import Any

from ritmelli import diagnostics
from ritmelli.diagnostics.calls import Record
from ritmelli.machine.installed import SAVED_KEY, SILENT

if sys.platform == "win32":
    import winreg

WAIT_S = 2.0
AGAIN_S = 1.0
SETTLE_S = 2.0
CHECK_MAX_S = 30.0
MOST_FAULTS = 5

Target = tuple[int, dict[str, Any], str, int]


@dataclass(frozen=True)
class Report:
    """The check after a restart: the line for the setup log, the silent devices, True
    when it still runs inside a driver, and its first errors, which name no device. With
    no device checked or silent, or a check that broke or hung, silent is None."""

    summary: str
    silent: list[str] | None
    stuck: bool = False
    faults: tuple[Record, ...] = ()


def _listen(
    sd: Any, targets: list[Target], wait_s: float, faults: list[Record]
) -> tuple[list[str], list[str]]:
    """Opens the targets together and waits up to wait_s for the first frame of each.
    The names that opened and gave nothing, and those that did not open. The errors of
    these go in faults, worth no report: another program may hold the device."""
    frames: dict[tuple[int, str], int] = {}
    opened: list[tuple[tuple[int, str], str, Any]] = []
    failed: list[str] = []
    for index, device, kind, channels in targets:
        key = (index, kind)
        frames[key] = 0

        def count(data: Any, n: int, *_: object, key: tuple[int, str] = key) -> None:
            if key[1] == "out":
                data[:] = bytes(len(data))
            frames[key] += n

        stream_type = sd.RawInputStream if kind == "in" else sd.RawOutputStream
        try:
            stream = stream_type(
                device=index,
                channels=channels,
                samplerate=device["default_samplerate"],
                dtype="float32",
                extra_settings=sd.WasapiSettings(auto_convert=True),
                callback=count,
            )
            stream.start()
            opened.append((key, device["name"], stream))
        except Exception as error:
            failed.append(device["name"])
            faults.append(diagnostics.described(error, "mic_check") | {"opens": False})
    end = time.monotonic() + wait_s
    while time.monotonic() < end and any(frames[key] == 0 for key, _, _ in opened):
        time.sleep(0.02)
    for _, _, stream in opened:
        with contextlib.suppress(Exception):
            stream.close()
    return sorted({name for key, name, _ in opened if frames[key] == 0}), failed


def run(
    names: Collection[str] | None = None, faults: list[Record] | None = None
) -> dict[str, list[str]]:
    """Each active input and output of Windows, by WASAPI as the app opens them. A
    silent one gets a second chance, with twice the time: a Bluetooth headset takes
    a while to open its voice channel. The devices checked, the silent ones, and
    those that did not open, which are not silent. With names, only those named. With
    faults, the errors of those that did not open go in it."""
    import sounddevice as sd

    faults = [] if faults is None else faults
    apis = sd.query_hostapis()
    wasapi = next((i for i, api in enumerate(apis) if "WASAPI" in api["name"]), None)
    targets: list[Target] = [
        (index, device, kind, channels)
        for index, device in enumerate(sd.query_devices())
        if device["hostapi"] == wasapi and "[Loopback]" not in device["name"]
        if names is None or device["name"] in names
        for kind, channels in (
            ("in", device["max_input_channels"]),
            ("out", device["max_output_channels"]),
        )
        if channels > 0
    ]
    silent, failed = _listen(sd, targets, WAIT_S, faults)
    if silent:
        time.sleep(AGAIN_S)
        again = [target for target in targets if target[1]["name"] in silent]
        silent, refused = _listen(sd, again, WAIT_S * 2, faults)
        failed += refused
    checked = sorted({target[1]["name"] for target in targets} - set(failed))
    return {"checked": checked, "silent": silent, "failed": sorted(set(failed))}


def record(silent: list[str]) -> None:
    """The silent devices of the last check, in the registry. An empty list deletes
    the value without making the key: the uninstall leaves nothing behind."""
    with contextlib.suppress(FileNotFoundError):
        if silent:
            with winreg.CreateKeyEx(
                winreg.HKEY_LOCAL_MACHINE, SAVED_KEY, 0, winreg.KEY_SET_VALUE
            ) as key:
                winreg.SetValueEx(key, SILENT, 0, winreg.REG_MULTI_SZ, silent)
        else:
            with winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE, SAVED_KEY, 0, winreg.KEY_SET_VALUE
            ) as key:
                winreg.DeleteValue(key, SILENT)


def recorded() -> list[str]:
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, SAVED_KEY) as key:
            return list(winreg.QueryValueEx(key, SILENT)[0])
    except OSError:
        return []


def after_restart(done: list[Report] | None = None) -> Report:
    """The check, in a thread of its own: one that a driver breaks, or that runs past
    CHECK_MAX_S, counts as not done, and the setup goes on. One that checked nothing,
    as in a session with no audio, leaves the registry as it was. A check that ended
    goes in done first, since the registry may refuse the silent devices."""
    time.sleep(SETTLE_S)
    box: list[dict[str, list[str]] | str] = []
    faults: list[Record] = []

    def check() -> None:
        try:
            box.append(run(faults=faults))
        except Exception as error:
            faults.append(diagnostics.described(error, "mic_check"))
            box.append(f"{type(error).__name__}: {error}")

    thread = threading.Thread(target=check, daemon=True)
    thread.start()
    thread.join(CHECK_MAX_S)
    stuck = not box
    found = f"still running after {CHECK_MAX_S:.0f} s" if stuck else box[0]
    first = tuple(faults[:MOST_FAULTS])
    if isinstance(found, str):
        return Report(f"devices: not checked ({found})", None, stuck, first)
    summary = f"devices: {len(found['checked'])} checked"
    if found["silent"]:
        summary += f"; silent: {'; '.join(found['silent'])}"
    if found["failed"]:
        summary += f"; couldn't open: {'; '.join(found['failed'])}"
    silent = found["silent"] if found["checked"] or found["silent"] else None
    report = Report(summary, silent, faults=first)
    if done is not None:
        done.append(report)
    if found["checked"]:
        record(found["silent"])
    return report

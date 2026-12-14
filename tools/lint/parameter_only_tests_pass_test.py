import ast
from pathlib import Path

import parameter_only_tests_pass as rule
import pytest

REGISTRY = """\
class Registry:
    def SetValueEx(self, key: str, name: str, _: int, kind: int, data: Data) -> None:
        self.keys[key][name.lower()] = (name, data, kind)

    def fx(self, endpoint: str = EP) -> dict[str, Data]:
        return self.values(rf"{CAPTURE_KEY}\\{endpoint}\\FxProperties")

    def mic(
        self, fx: dict[str, Data], endpoint: str = EP, off: int = 0
    ) -> dict[str, Data]:
        \"\"\"A microphone in the PC with these slots, and its enhancements on or off.\"\"\"
        base = rf"{CAPTURE_KEY}\\{endpoint}"
        self.SetValueEx(self.CreateKeyEx("HKLM", base), "DeviceState", 0, DWORD, 1)
        props = self.CreateKeyEx("HKLM", base + r"\\Properties")
        self.SetValueEx(props, NO_ENHANCEMENTS, 0, DWORD, off)
        key = self.CreateKeyEx("HKLM", base + r"\\FxProperties")
        for name, data in fx.items():
            self.SetValueEx(key, name, 0, MULTI if isinstance(data, list) else SZ, data)
        return self.fx(endpoint)
"""
MIC_FIXED = REGISTRY.replace(", endpoint: str = EP, off", ", off").replace(
    "fx(endpoint)", "fx(EP)"
)
LAPTOP = """
    def laptop(self, mfx_modes: list[str], endpoint: str = EP) -> dict[str, Data]:
        lists = {EFX_LIST: [EFX_FM], MFX_LIST: [MFX_2, MFX_FM], EFX_MODES: MODES}
        return self.mic(
            {ASSOCIATION: ANY_NODE, **lists, MFX_MODES: mfx_modes}, endpoint
        )


def test_two_microphones_with_the_same_echo_canceller_share_a_host(reg) -> None:
    reg.laptop(MODES)
    reg.laptop(MODES, EP2)
"""
MIC_TESTS = """

def test_the_vendor_original_is_saved_value_by_value(reg: Registry) -> None:
    before = reg.mic({ASSOCIATION: ANY_NODE, SFX: SFX_2, EFX: EFX_FM})
    assert reg.fx() == {ASSOCIATION: ANY_NODE, SFX: SFX_2, LFX: FILTER_CLSID, **efx}


def test_what_the_filter_creates_is_listed_and_enhancements_turn_on(reg) -> None:
    assert reg.mic({}, off=1) == {}
    assert (reg.fx()[ASSOCIATION], reg.values(props)[NO_ENHANCEMENTS]) == (ANY_NODE, 0)


def test_a_microphone_gone_from_the_pc_is_left_out(reg: Registry) -> None:
    reg.mic({})
    assert [mic[0] for mic in mic_slots.microphones()] == [EP2, EP]
"""
CASES = {
    "#26": {
        "src/ritmelli/machine/processes.py": "\n" * 70
        + "def app_open(folder: str | None = None) -> bool:\n"
        + "    here = (Path(sys.executable).parent if folder is None else Path(folder)).resolve()\n",
        "src/ritmelli/machine/processes_test.py": """\
from ritmelli.machine import processes


def test_a_ritmelli_exe_of_the_folder_counts_as_open(tmp_path: Path) -> None:
    assert processes.app_open(str(app))
    assert not processes.app_open(str(other))
""",
        "src/ritmelli/update/client.py": """\
class Machine(Protocol):
    def app_open(self) -> bool: ...


def _wait_for_the_app(machine: Machine) -> None:
    while machine.app_open():
        time.sleep(CLOSE_WAIT_S)
""",
        "installer/third_party.py": """\
def app_open(out: Path) -> list[str]:
    return []


def main(args: list[str]) -> None:
    app_open(Path(args[1]))
""",
    },
    "#60": {
        "installer/third_party.py": "\n" * 19
        + "from importlib.metadata import Distribution, distributions\n"
        + "\n" * 79
        + "def package_sections(names: set[str], packages: list[Distribution]) -> list[Section]:\n"
        + "    found = owners(packages)\n"
        + "\n" * 47
        + """\
def main(args: list[str]) -> None:
    app, out = Path(args[0]), Path(args[1])
    sections = [
        (f"Python {sys.version.split()[0]}", components, python),
        *package_sections(frozen_names(app), list(distributions())),
    ]
""",
        "installer/third_party_test.py": """\
import third_party


def test_a_name_of_no_package_stops_the_build(tmp_path: Path) -> None:
    packages = venv(tmp_path, {"pyinstaller": "COPYING.txt"})
    third_party.package_sections(FROZEN | {"stray"}, packages)
""",
    },
    "#54": {
        "src/ritmelli/machine/mic_slots_test.py": "\n" * 83 + MIC_FIXED + MIC_TESTS
    },
    "#42": {
        "src/ritmelli/machine/filter_dll.py": "\n" * 16
        + "from ritmelli.machine.installed import SAVED_KEY, system32\n"
        + "\n" * 102
        + "def restart(only_service: bool) -> str | None:\n"
        + '    command = "Restart-Service AudioEndpointBuilder -Force -ErrorAction Stop"\n'
        + "\n" * 19
        + "def forget(key: str = SAVED_KEY) -> None:\n"
        + "    winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key, 0, winreg.KEY_SET_VALUE)\n",
        "src/ritmelli/machine/filter_dll_test.py": """\
from ritmelli.machine import filter_dll


def test_new_sources_or_v0_7_0_put_back_stop_the_sound_once(pc: PC) -> None:
    assert filter_dll.restart(only_service) == (late if pc.slow else None)


def test_the_remove_forgets_the_digest_and_keeps_the_hosts(pc: PC) -> None:
    filter_dll.forget()
    filter_dll.forget()
""",
    },
    "#152": {
        "tools/lint/constant_with_no_reader.py": "\n" * 35
        + "READ = read_elsewhere(ROOT)\n"
        + "\n" * 15
        + """\
def check(
    path: Path, tree: ast.Module, _source: str, read: set[tuple[str, str]] = READ
) -> list[tuple[int, str]]:
    known = {name for module, name in read if module == path.stem}
""",
        "tools/lint/run.py": """\
def hits(root: Path, checks: dict[str, Check]) -> list[str]:
    for name, check in checks.items():
        for line, message in check(where, tree, source):
            found.append(f"{where.as_posix()}:{line}: {name}: {message}")
""",
        "tools/lint/constant_with_no_reader_test.py": """\
import constant_with_no_reader as rule


def flagged(root: Path, files: dict[str, str]) -> list[str]:
    read = rule.read_elsewhere(root)
    return [line for line, _ in rule.check(Path(where), ast.parse(text), text, read)]
""",
        "src/ritmelli/machine/mic_check.py": """\
def after_restart() -> Report:
    def check() -> None:
        box.append(run())

    thread = threading.Thread(target=check, daemon=True)
""",
    },
    "#740": {
        "tools/check.py": "\n" * 79
        + """\
def ran(root: Path, command: list[str], stderr: int) -> CompletedProcess[bytes]:
    return subprocess.Popen(command, cwd=root, stderr=stderr)


def report(root: Path, command: list[str]) -> None:
    ran(root, command, subprocess.DEVNULL)


def verify(root: Path, command: list[str]) -> None:
    ran(root, command, subprocess.DEVNULL)
""",
        "tools/check_limit_test.py": """\
import check


def test_a_step_past_its_limit_is_stopped(tmp_path: Path) -> None:
    check.ran(tmp_path, ["uv", "run", "pytest"], subprocess.STDOUT)
""",
        "tools/finding.py": """\
def note(args: Namespace) -> str:
    return cleaned(args.ran, args.output)
""",
    },
}
FLAGGED = {
    "#26": ("src/ritmelli/machine/processes.py", 71, 1, "folder", "app_open", "None"),
    "#60": (
        "installer/third_party.py",
        100,
        1,
        "packages",
        "package_sections",
        "list(distributions())",
    ),
    "#54": ("src/ritmelli/machine/mic_slots_test.py", 88, 0, "endpoint", "fx", "EP"),
    "#42": ("src/ritmelli/machine/filter_dll.py", 141, 0, "key", "forget", "SAVED_KEY"),
    "#152": ("tools/lint/constant_with_no_reader.py", 53, 1, "read", "check", "READ"),
    "#740": ("tools/check.py", 80, 1, "stderr", "ran", "subprocess.DEVNULL"),
}
PASSES = {
    "src/ritmelli/machine/mic_slots_test.py": REGISTRY + LAPTOP + MIC_TESTS,
    "src/ritmelli/machine/mic_check.py": """\
def _first_frames(sd: Any, targets: list[Target], wait_s: float) -> None:
    for index, device, kind, channels in targets:
        key = (index, kind)

        def count(data: Any, n: int, *_: object, key: tuple[int, str] = key) -> None:
            frames[key] += n

        sd.RawInputStream(device=index, channels=channels, callback=count).start()
""",
    "src/ritmelli/ports/process/run.py": (
        "def spawn_detached(argv: Sequence[str], hidden: bool = True) -> int:\n    ...\n"
    ),
    "src/ritmelli/machine/processes.py": """\
from ritmelli.ports.process.run import spawn_detached

launch = spawn_detached
""",
    "src/ritmelli/audio/stream.py": """\
class Stream(threading.Thread):
    def join(self, timeout: float | None = None) -> None:
        self.stopped.wait(timeout)


def stop(stream: Stream) -> None:
    stream.join()
""",
    "src/ritmelli/update/client_test.py": """\
class Fake:
    def __init__(self, open: bool = False) -> None:
        self.open = open


def test_an_open_ritmelli_keeps_the_setup_ready_until_it_closes(tmp_path) -> None:
    state, machine = run(tmp_path, Fake(open=True))
""",
    "src/ritmelli/machine/filter_dll.py": (
        "def place(dll: str, folder: str, key: str = SAVED_KEY) -> bool:\n    ...\n"
    ),
    "src/ritmelli/machine/protected_folder.py": (
        "def unprotected_reason(folder: str | None = None) -> str | None:\n    ...\n"
    ),
    "installer/e2e/protected_verdict.ps1": (
        "$code = 'from ritmelli.machine.protected_folder import unprotected_reason'\n"
    ),
    "installer/e2e/filter_dll.ps1": """\
function Place($dll) {
  $out = uv run --project $root python -c 'import sys; from ritmelli.machine import filter_dll; sys.exit(filter_dll.place(*sys.argv[1:]))' $dll $folder $Key
}
""",
    "tools/finding.py": """\
def main(argv: list[str], gh: Callable[..., str] = run_gh) -> int:
    args = parse(argv)
""",
    "typings/_pytest/monkeypatch.pyi": """\
class MonkeyPatch:
    def delenv(self, name: str, raising: bool = ...) -> None: ...
""",
    "src/ritmelli/audio/hooks.py": """\
import hooks


def run(mode: int = 0) -> None:
    ...


class Runner:
    def step(self, mode: int = 0) -> None:
        ...

    def start(self) -> object:
        return self.step

    @classmethod
    def build(cls, mode: int = 0) -> None:
        ...

    @classmethod
    def factory(cls) -> object:
        return cls.build


HANDLE = hooks.run
""",
}


def hits(
    root: Path, files: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> list[str]:
    for where, text in files.items():
        (root / where).parent.mkdir(parents=True, exist_ok=True)
        (root / where).write_text(text, "utf-8")
    monkeypatch.setattr(rule, "ROOT", root)
    monkeypatch.setattr(rule, "CALLS", rule.index())
    python = {w: text for w, text in files.items() if w.endswith((".py", ".pyi"))}
    return [
        f"{where}:{line}: {said}"
        for where, text in python.items()
        for line, said in rule.check(Path(where), ast.parse(text), text)
    ]


@pytest.mark.parametrize("pr", CASES)
def test_it_flags_each_occurrence(
    pr: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    where, line, tests, param, name, value = FLAGGED[pr]
    said = rule.SAY.format(rule.WHO[tests], param, name, value)
    assert hits(tmp_path, CASES[pr], monkeypatch) == [f"{where}:{line}: {said}"]

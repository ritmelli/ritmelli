import child_process_with_no_time_limit as rule
import pytest
from child_process_with_no_time_limit_test import flagged

SHOOT = """\
async def shoot(argv: list[str], /) -> int:
    cast(io.TextIOWrapper, sys.stdout).reconfigure(encoding="utf-8")
    words = iter(argv)
    pairs = [(word, next(words)) for word in words]
    given, steps = dict(pairs), [pair for pair in pairs if pair[0] not in OPTIONS]
    with (
        subprocess.Popen([*MOCK, given["--seed"]], stdin=PIPE, stdout=PIPE) as mock,
        tempfile.TemporaryDirectory() as profile,
        subprocess.Popen(browser(profile), stderr=PIPE) as opened,
    ):
        try:
            ports = json.loads(cast(IO[bytes], mock.stdout).readline())
            lines = cast(IO[bytes], opened.stderr)
            found = next((line for line in lines if line.startswith(LISTENING)), b"")
        finally:
            opened.kill()
"""
ECHOED = """\
def echoed(root: Path, command: list[str]) -> CompletedProcess[bytes]:
    lines: list[bytes] = []
    with subprocess.Popen(
        command, cwd=root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT
    ) as step:
        for line in cast(IO[bytes], step.stdout):
            sys.stdout.buffer.write(line)
"""
BROWSER = """\
@contextlib.contextmanager
def browser(folder: Path, /) -> Generator[str]:
    with tempfile.TemporaryDirectory(dir=folder, ignore_cleanup_errors=True) as scratch:
        child = subprocess.Popen(
            [sys.executable, "-u", str(SHOT), "--open"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            encoding="utf-8",
            env=os.environ | dict.fromkeys(TEMP, scratch),
        )
        try:
            yield cast(IO[str], child.stdout).readline().strip()
        finally:
            ended(child)
"""
CASES = {
    "#633": ("tools/shot.py", 162, SHOOT, [173, 175]),
    "#734": ("tools/check.py", 80, ECHOED, [85]),
    "#1180": ("migration/theme.py", 27, BROWSER, [38]),
}
READS = """\
def measured(argv: list[str]) -> bytes:
    child: subprocess.Popen[bytes] = subprocess.Popen(argv, stdout=PIPE, stderr=PIPE)
    child.stderr.readlines()
    next(child.stdout)
    lines = [line for line in child.stderr]
    lines += [line for line in iter(cast(IO[bytes], child.stdout).readline, b"")]
    return child.stdout.read()
"""
LIMITED = """\
def started(command: list[str]) -> dict[str, str]:
    app = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    lines: queue.Queue[bytes] = queue.Queue()
    threading.Thread(target=lambda: lines.put(app.stdout.readline())).start()
    return json.loads(lines.get(timeout=START_TIMEOUT))


async def shoot(argv: list[str], /) -> int:
    with subprocess.Popen([*MOCK, argv[1]], stdin=PIPE, stdout=PIPE) as mock:
        ports = json.loads(printed(mock, cast(IO[bytes], mock.stdout), b""))
        for role in ports:
            print(role, ports[role])
        for role in json.loads(printed(mock, cast(IO[bytes], mock.stdout), b"")):
            print(role)
        mock.stdout.close()


def measured(argv: list[str]) -> float:
    found: list[str]
    child: subprocess.Popen[bytes] = spawn_below_normal_with_stderr(argv, MEASURE_S)
    found = INTEGRATED.findall(child.stdout.read())
"""


@pytest.mark.parametrize("pr", CASES)
def test_it_flags_each_read_of_a_pipe_of_popen(pr: str) -> None:
    path, first, source, lines = CASES[pr]
    assert sorted(line for line, _ in flagged(path, first, source)) == lines


def test_it_flags_each_way_to_read_a_pipe_with_its_message() -> None:
    found = flagged("tools/ui.py", 1, READS)
    assert sorted(found) == [(n, rule.PIPE_READ) for n in (3, 4, 5, 6, 7)]


def test_a_read_in_a_thread_a_pipe_handed_on_and_the_output_of_no_popen_pass() -> None:
    assert flagged("tools/ui.py", 1, LIMITED) == []

import ast
import shutil
from pathlib import Path

import command_scenarios_across_files as rule
import pytest

ROOT = Path(__file__).resolve().parents[2]
FEATURES = "src/ritmelli/features"
MODULE = """\
from ritmelli.kernel import Command, Result


class Done(Result): ...


class {}(Command): ...
"""
RUNNER = "from ritmelli.testing import run\n"
SCENARIO = """

def test_{}() -> None:
    assert run(START, {}("r1"))
"""
STOP = """\
def test_the_stop_takes_the_lane_of_a_quick_sound_asked_before_it() -> None:
    horn = Record("r2", "Horn", 5.0, None, None, None, "")
    asked = run(LibraryState(shelf=(horn,)), Play("r2"))
    (find,) = asked.effects
    lanes = {effect.lane for effect in run(asked.state, Stop()).effects}
    assert find.lane in lanes - {None}
"""
PACKED = """\
def test_the_example_and_each_bad_target_or_duration_refuse_with_no_change() -> None:
    example = sent(Enqueue)
    refused = (
        (example, "not_on_shelf"),
        (Enqueue(), "nothing_to_queue"),
    )
    assert [run(State(), each) for each, _ in refused] == [
        Outcome(State(), rejected=Rejected(f"queue.{key}")) for _, key in refused
    ]
"""
IN_MODULE = """\
ENQUEUE = Enqueue(youtube_id="abcdefghijk", title="X")


def test_with_the_shelf_file_not_open_the_video_queues_and_asks_no_download() -> None:
    blocked = PLAYING.put(LibraryState(unread=("library/shelf.json",)))
    assert run(blocked, ENQUEUE) == Outcome(blocked.put(queued))
"""
IN_TEST = """\
def test_the_example_moves_its_entry_to_the_top_and_the_built_order_stays() -> None:
    example = sent(Move)
    start = replace(QUEUE, items=(Q2, Q1, S3))
    assert run(start, example) == Outcome(State().put(QUEUE), events=CHANGED)


@pytest.mark.parametrize("example", [Remove("q1"), Remove("q2")])
def test_each_entry_leaves(example: Remove) -> None:
    assert run(QUEUE, example).state != QUEUE
"""
PARAMETER = """\
@pytest.mark.parametrize(
    ("sent", "mic", "headphones", "missing"),
    [
        (ChooseDevices("default"), "default", "Phones", "devices.missing_headphones"),
        (ChooseDevices(headphones="default"), "Gone", "default", "devices.missing_mic"),
        (ChooseDevices("Mic", ""), "Mic", "", None),
    ],
)
def test_a_choice_that_opens_saves_those_named_and_says_one_left_out_is_missing(
    sent: ChooseDevices, mic: str, headphones: str, missing: str | None
) -> None:
    asked = run(GONE, sent).reply_on
"""
CALLED = """\
@pytest.mark.parametrize(
    ("record", "events", "refused"),
    (
        ("r2", (TempoAsked(), SimilarAsked()), (VIDEO,)),
        ("r1", (NextChanged(), TempoAsked()), ()),
    ),
)
def test_a_similar_entry_that_leaves_with_its_record_stays_out_and_asks_to_fill_its_place(
    record: str, events: tuple[Event, ...], refused: tuple[str, ...]
) -> None:
    done = run(SHELF.put(queue), Delete(record))
"""
NO_RUN = """\
def test_the_end_of_the_wait_takes_the_duck_off() -> None:
    ducking = State().put(MixState(ducked=Duck(6.0, 2000)))
    assert waited(ducking, ended) == Outcome(State().put(MixState()))
"""
FORMS = {
    "playback/stop_test.py:36": (STOP, {"Play": 0, "Stop": 1}),
    "queue/enqueue_test.py:30": (PACKED, {"Enqueue": 1}),
    "queue/enqueue_download_test.py:27": (IN_MODULE, {"Enqueue": 1}),
    "queue/move_test.py:17": (IN_TEST, {"Move": 1, "Remove": 2}),
    "devices/on_devices_opened_test.py:47": (PARAMETER, {"ChooseDevices": 3}),
    "library/delete_list_test.py:38": (CALLED, {"Delete": 2}),
    "session/on_waited_test.py:7": (NO_RUN, {"Duck": 0}),
}
CASES = {
    "#584": ("Play", {"play": 3, "play_on_top": 3}),
    "#704": ("Enqueue", {"enqueue": 3, "enqueue_download": 2}),
    "#849": ("ChooseDevices", {"choose_devices": 3, "on_devices_opened": 4}),
    "#1242": (
        "Delete",
        {"delete": 3, "delete_in_use": 1, "delete_loudness": 2, "delete_order": 1},
    ),
    "#1260": (
        "Delete",
        {
            "delete": 3,
            "delete_deck": 2,
            "delete_in_use": 1,
            "delete_loudness": 3,
            "delete_order": 3,
        },
    ),
    "#1323": (
        "Delete",
        {
            "delete": 3,
            "delete_deck": 3,
            "delete_in_use": 1,
            "delete_list": 1,
            "delete_loudness": 3,
            "delete_order": 3,
        },
    ),
    "#1381": (
        "Delete",
        {
            "delete": 3,
            "delete_album_track": 1,
            "delete_deck": 3,
            "delete_in_use": 1,
            "delete_list": 3,
            "delete_loudness": 3,
            "delete_order": 3,
        },
    ),
}
ONE_MORE = SCENARIO.format("one_more", "{}")


def hits(path: str, source: str) -> list[tuple[int, str]]:
    return rule.check(Path(path), ast.parse(source), source)


def file_for(stem: str) -> str:
    return rule.TESTS[0].replace("*", stem)


def planted(folder: str, command: str, counts: dict[str, int]) -> list[tuple[int, str]]:
    (rule.ROOT / folder).mkdir(parents=True)
    module = f"{folder}/{next(iter(counts))}.py"
    (rule.ROOT / module).write_text(MODULE.format(command), "utf-8")
    (rule.ROOT / folder / file_for("stop")).write_text(RUNNER + STOP, "utf-8")
    for name, count in counts.items():
        tests = "".join(SCENARIO.format(n, command) for n in range(count))
        (rule.ROOT / folder / file_for(name)).write_text(RUNNER + tests, "utf-8")
    return hits(module, MODULE.format(command))


def command(path: Path) -> str:
    return "".join(map(str.title, path.stem.split("_")))


def test_each_occurrence_fails_on_the_module_of_its_command(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(rule, "ROOT", tmp_path)
    found = {
        pr: planted(f"{FEATURES}/{pr[1:]}", name, counts)
        for pr, (name, counts) in CASES.items()
    }
    assert found == {
        pr: [(1, rule.MESSAGE.format(sum(counts.values()), name, len(counts)))]
        for pr, (name, counts) in CASES.items()
    }


def test_three_pass_a_fourth_fails_and_a_command_outside_the_features_is_not_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(rule, "ROOT", tmp_path)
    three = planted(f"{FEATURES}/three", "Play", {"play": 2, "play_on_top": 1})
    four = planted(f"{FEATURES}/four", "Play", {"play": 2, "play_on_top": 2})
    kernel = planted("src/ritmelli/kernel", "Skip", {"command": 4})
    assert (three, four, kernel) == ([], [(1, rule.MESSAGE.format(4, "Play", 2))], [])


def test_a_test_counts_for_the_command_its_last_run_sends_with_its_cases() -> None:
    counted = {
        where: {name: rule.scenarios(ast.parse(source), {name}) for name in counts}
        for where, (source, counts) in FORMS.items()
    }
    assert counted == {where: counts for where, (_, counts) in FORMS.items()}


def test_no_annotated_name_of_a_feature_test_holds_a_command() -> None:
    trees = {p: ast.parse(p.read_bytes()) for p in (ROOT / FEATURES).glob("*/*.py")}
    classes = [n for t in trees.values() for n in t.body if isinstance(n, ast.ClassDef)]
    commands = {n.name for n in classes if "Command" in map(ast.unparse, n.bases)}
    tests = [t for p, t in trees.items() if any(map(p.match, rule.TESTS))]
    found = [n for t in tests for n in t.body if isinstance(n, ast.AnnAssign)]
    names = [(n, x.id) for n in found for x in ast.walk(n) if isinstance(x, ast.Name)]
    assert "Delete" in commands
    assert [ast.unparse(n) for n, name in names if name in commands] == []


def test_every_file_of_the_features_passes() -> None:
    files = sorted((ROOT / FEATURES).glob("*/*.py"))
    sources = {p.relative_to(ROOT).as_posix(): p.read_text("utf-8") for p in files}
    assert [path for path, source in sources.items() if hits(path, source)] == []


def test_each_held_command_fails_with_one_more_scenario(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(rule, "ROOT", tmp_path)
    held = [Path(path) for path in rule.HELD]
    for folder in {path.parent for path in held}:
        shutil.copytree(ROOT / folder, tmp_path / folder)
    for path in held:
        more = tmp_path / path.with_name(file_for(f"{path.stem}_more"))
        more.write_text(RUNNER + ONE_MORE.format(command(path)), "utf-8")
    sources = {path: (ROOT / path).read_text("utf-8") for path in rule.HELD}
    found = {path: hits(path, source) for path, source in sources.items()}
    counted = {path: [text.split()[0] for _, text in found[path]] for path in found}
    assert counted == {path: [str(count + 1)] for path, count in rule.HELD.items()}

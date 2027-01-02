import ast
from pathlib import Path

import pytest
import test_ignores_a_join_that_ran_out as rule

LIVED = """\
def lived(argv: list[str], act: Callable[[Child], None]) -> Child:
    before = set(threading.enumerate())
    child = open_child([PYTHON, "-c", *argv], heard, said, timeout)
    followers = set(threading.enumerate()) - before
    act(child)
    for each in followers:
        each.join(5)
    return child
"""
OPENS = """\
def test_a_child_that_does_not_open_ends_the_session_as_crashed() -> None:
    for most in (1, 2):
        with monkeypatch.context() as few_threads:
            started = FewThreads(few_threads, most)
            with pytest.raises(RuntimeError) as raised:
                opened.ask(QUIET)
        for each in started:
            each.join(5)
        assert (opened.heard(), opened.events.empty()) == (CRASHED, True)
"""
OCCURRENCES = {"#3077": (LIVED, 42, 7), "#3104": (OPENS, 236, 8)}
ANOTHER_FUNCTION_ASKS = """\
class Reader(Frozen):
    def close_while_it_is_alive(self) -> None:
        self.thread.join(1)
        self.thread.join(1.5)
        self.thread.join(timeout=20)


def ended(reader: Reader) -> bool:
    return not reader.thread.is_alive()
"""
ASKED_OUTSIDE_THE_INNER_FUNCTION = """\
def test_a_window_that_closes_ends_its_thread() -> None:
    def life(window: Window) -> None:
        opening.join(1)

    lived(life)
    assert not opening.is_alive()
"""
NO_LIMIT_IGNORED = """\
def test_a_second_ask_waits_for_the_first(limit: float) -> None:
    second.join(0.2)
    first.set()
    second.join()
    third.join(limit)
    real_join(5)
    codes.append(child.join(5) or child.exitcode)
"""


def flagged(source: str) -> list[int]:
    found = rule.check(Path("src/a_test.py"), ast.parse(source), source)
    assert all(message == rule.MESSAGE for _, message in found)
    return [line for line, _ in found]


@pytest.mark.parametrize("pr", OCCURRENCES)
def test_it_flags_each_occurrence_at_its_line(pr: str) -> None:
    source, line, inside = OCCURRENCES[pr]
    assert flagged("\n" * (line - inside) + source) == [line]


def test_each_form_is_flagged_when_only_another_function_asks() -> None:
    assert flagged(ANOTHER_FUNCTION_ASKS) == [3, 4, 5]


def test_a_join_in_an_inner_function_passes_when_the_outer_one_asks() -> None:
    assert flagged(ASKED_OUTSIDE_THE_INNER_FUNCTION) == []


def test_a_pause_no_written_limit_a_plain_function_and_a_join_in_a_call_pass() -> None:
    assert flagged(NO_LIMIT_IGNORED) == []

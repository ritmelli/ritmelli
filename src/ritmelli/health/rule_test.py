from ritmelli.diagnostics.calls_test import Told
from ritmelli.health.episode_test import watch
from ritmelli.health.rule import Rule, rules
from ritmelli.health.rules.untaken_effect import UNTAKEN_S, untaken_effect
from ritmelli.health.watch import shipped

OPENS = {
    "playback.silent_midway": 3,
    "playback.sounds_while_paused": 1,
    "playback.sounds_while_stopped": 1,
    "playback.sounds_while_closing": 1,
    "playback.stuck_loading": 1,
    "queue.ended_early": 1,
    "playback.gave_up": 3,
    "queue.stopped": 3,
}


def test_a_rule_joins_the_list_with_its_code_and_its_wait() -> None:
    assert Rule("voice.effect_not_taken", UNTAKEN_S, untaken_effect, 0) in rules


def test_only_these_rules_are_ever_worth_a_report() -> None:
    assert {each.code: each.opens for each in shipped() if each.opens} == OPENS


def opened(recorded: Told, opens: int, after: float, seconds: str) -> list[bool]:
    recorded.clear()
    watch(recorded, after, seconds, opens)
    return [each["opens"] for each in recorded]


def test_a_rule_is_worth_a_report_from_its_time_on_and_never_as_a_wait_ends(
    recorded: Told,
) -> None:
    from_the_third = [False, False, False, True, False, True]
    assert opened(recorded, 3, 0.0, ".aBbcDe") == from_the_third
    assert opened(recorded, 3, 0.0, ".1a1b1") == [False, False, False, True, False]
    two_waits = f".aaa{'.' * 62}aaa."
    assert opened(recorded, 1, 2.0, two_waits) == [True, False] * 2

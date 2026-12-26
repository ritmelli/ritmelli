from ritmelli.health.rule import Rule, rules
from ritmelli.health.rules.stuck_loading import STUCK_LOADING_S, stuck_loading


def test_a_rule_joins_the_list_with_its_code_and_its_wait() -> None:
    assert Rule("playback.stuck_loading", STUCK_LOADING_S, stuck_loading) in rules

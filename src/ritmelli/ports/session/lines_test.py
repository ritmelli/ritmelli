from itertools import product

from ritmelli.ports.session.effects import (
    OpenSession,
    SessionEnded,
    SessionLinked,
    SessionLost,
    SessionVoiceChanged,
)
from ritmelli.ports.session.lines import ChildLine
from ritmelli.ports.session.mock_test import REASONS

INVITE = "invite-Example_0123456789-ABCDEFGHIJKLMNopq"
WORDS = (
    "linked",
    "lost",
    "voice",
    "open",
    "ended",
    "host_left",
    "later",
    "late",
    INVITE,
)
SESSION = OpenSession(INVITE, voice=True, lane="session.link")
TOLD = {
    "linked": SessionLinked(of=SESSION),
    "lost": SessionLost(of=SESSION),
    "voice linked": SessionVoiceChanged(of=SESSION, blocked="linked"),
    "voice lost": SessionVoiceChanged(of=SESSION, blocked="lost"),
    "voice voice": SessionVoiceChanged(of=SESSION, blocked="voice"),
    "voice open": SessionVoiceChanged(of=SESSION, blocked=None),
    "voice ended": SessionVoiceChanged(of=SESSION, blocked="ended"),
    "voice host_left": SessionVoiceChanged(of=SESSION, blocked="host_left"),
    "voice later": SessionVoiceChanged(of=SESSION, blocked="later"),
    "voice late": SessionVoiceChanged(of=SESSION, blocked="late"),
    f"voice {INVITE}": SessionVoiceChanged(of=SESSION, blocked=INVITE),
    "ended linked": SessionEnded(of=SESSION, reason="failed"),
    "ended lost": SessionEnded(of=SESSION, reason="lost"),
    "ended voice": SessionEnded(of=SESSION, reason="failed"),
    "ended open": SessionEnded(of=SESSION, reason="failed"),
    "ended ended": SessionEnded(of=SESSION, reason="failed"),
    "ended host_left": SessionEnded(of=SESSION, reason="host_left"),
    "ended later": SessionEnded(of=SESSION, reason="failed"),
    "ended late": SessionEnded(of=SESSION, reason="failed"),
    f"ended {INVITE}": SessionEnded(of=SESSION, reason="failed"),
}


def test_of_all_lines_of_up_to_four_words_only_the_known_ones_give_an_event() -> None:
    lines = [" ".join(words) for n in range(5) for words in product(WORDS, repeat=n)]
    events = {line: ChildLine.event_of(SESSION, line) for line in lines}
    assert {line: event for line, event in events.items() if event is not None} == TOLD


def test_each_reason_of_an_end_or_of_a_blocked_voice_comes_as_it_was_told() -> None:
    session = OpenSession("saturday-0123456789abcdef", voice=False)
    ends = [ChildLine.event_of(session, f"ended {reason}") for reason in REASONS]
    assert ends == [SessionEnded(of=session, reason=reason) for reason in REASONS]
    blocks = (
        "no_filter",
        "closed",
        "app_stopped",
        "unknown_mic",
        "late",
        "windows_mute",
        "call_mute",
        "Open",
        "open.",
    )
    voices = [ChildLine.event_of(session, f"voice {blocked}") for blocked in blocks]
    assert voices == [SessionVoiceChanged(of=session, blocked=each) for each in blocks]


def test_each_event_holds_the_session_it_was_given_and_not_an_equal_one() -> None:
    first, second = (OpenSession(INVITE, voice=False) for _ in range(2))
    for session in (SESSION, first, second, first):
        events = [ChildLine.event_of(session, line) for line in TOLD]
        same = [event.of is session for event in events if event is not None]
        assert same == [True] * len(TOLD)


def test_more_space_around_or_between_the_words_changes_nothing() -> None:
    for line, event in TOLD.items():
        wide, tabbed = line.replace(" ", "   "), line.replace(" ", "\t")
        spaced = (f" {line}", f"{line} ", wide, f"  {wide}  ", tabbed, f"\t{tabbed}\t")
        for each in spaced:
            assert ChildLine.event_of(SESSION, each) == event
    unknown = (" ", "\t", "voice ", " ended", "linked  lost", "voice\topen\tlate")
    events = {line: ChildLine.event_of(SESSION, line) for line in unknown}
    assert events == dict.fromkeys(unknown)


def test_a_word_in_another_case_or_with_another_letter_is_another_word() -> None:
    unknown = (
        "Linked",
        "linked.",
        "link",
        "Lost",
        "lost,",
        "los",
        "Voice open",
        "voices open",
        "voice:open",
        "Ended host_left",
        "end host_left",
        'fault {"type": "OSError"}',
        "Traceback (most recent call last):",
    )
    events = {line: ChildLine.event_of(SESSION, line) for line in unknown}
    assert events == dict.fromkeys(unknown)
    for reason in ("Host_left", "host_left.", "host", "Lost", "los"):
        event = ChildLine.event_of(SESSION, f"ended {reason}")
        assert event == SessionEnded(of=SESSION, reason="failed")

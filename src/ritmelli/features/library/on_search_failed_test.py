from ritmelli.features.library.on_search_failed import search_failed
from ritmelli.features.library.ops.youtube_check import PROBE
from ritmelli.kernel import Outcome, Rejected, State, message
from ritmelli.ports.http.effects import Get
from ritmelli.sources.effects import SearchFailed, SearchTracks


def test_a_search_that_failed_is_refused_with_the_reason_and_asks_youtube() -> None:
    failed = SearchFailed(SearchTracks("mock:fail", 8, 0), "mock failed")
    refused = Rejected("search.failed", detail="mock failed")
    asked = Get(PROBE, lane="library.youtube")
    assert search_failed(State(), failed) == Outcome(
        State(), effects=(asked,), rejected=refused
    )
    assert message(search_failed.__module__, refused.key, **refused.params).text == (
        "The YouTube search failed (mock failed)."
        " Check your internet connection and try again."
    )


def test_a_search_youtube_did_not_answer_in_time_is_refused_with_a_message() -> None:
    reason = "the youtube source didn't answer in 25 s"
    failed = SearchFailed(SearchTracks("paper moons", 8, 0), reason, late=True)
    late = message(search_failed.__module__, "search.failed.detail.late")
    refused = Rejected("search.failed", detail=late)
    asked = Get(PROBE, lane="library.youtube")
    assert search_failed(State(), failed) == Outcome(
        State(), effects=(asked,), rejected=refused
    )
    assert message(search_failed.__module__, refused.key, **refused.params).text == (
        "The YouTube search failed (YouTube didn't answer in time)."
        " Check your internet connection and try again."
    )

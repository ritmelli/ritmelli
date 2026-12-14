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


def test_a_search_youtube_was_late_on_or_quit_is_refused_with_a_message() -> None:
    searched = SearchTracks("paper moons", 8, 0)
    late = SearchFailed(searched, "source late", case="late")
    gone = SearchFailed(searched, "source quit", case="quit")
    keys = ("search.failed.detail.late", "search.failed.detail.quit")
    said = [message(search_failed.__module__, key) for key in keys]
    asked = Get(PROBE, lane="library.youtube")
    assert [search_failed(State(), failed) for failed in (late, gone)] == [
        Outcome(
            State(), effects=(asked,), rejected=Rejected("search.failed", detail=each)
        )
        for each in said
    ]

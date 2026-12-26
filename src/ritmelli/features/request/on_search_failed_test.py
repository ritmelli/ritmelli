from ritmelli.features.request.on_search_failed import search_failed
from ritmelli.kernel import Outcome, Rejected, State, message
from ritmelli.sources.effects import SearchFailed, SearchTracks


def test_a_search_that_failed_is_refused_with_the_reason() -> None:
    failed = SearchFailed(SearchTracks("text", 3, 0, tag="now"), "it broke")
    refused = Rejected("request.search_failed", detail="it broke")
    assert search_failed(State(), failed) == Outcome(State(), rejected=refused)
    assert message(search_failed.__module__, refused.key, **refused.params).text == (
        "The search for the song failed (it broke)."
        " Check the link, if you sent one, and your internet connection, and try again."
    )

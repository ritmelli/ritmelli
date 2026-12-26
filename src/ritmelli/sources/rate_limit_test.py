from ritmelli.sources.rate_limit import RATE_LIMIT

HELD_BACK = (
    "This content isn't available, try again later",
    "This session is rate-limited",
    "Rate limit",
    "Sign in to confirm you're not a bot",
    "Too many requests",
    "HTTP Error 429:",
)


def test_the_words_of_a_youtube_that_holds_this_pc_back_are_told() -> None:
    assert [text for text in HELD_BACK if not RATE_LIMIT.search(text)] == []
    assert not RATE_LIMIT.search("b-4290c1429: Video unavailable")

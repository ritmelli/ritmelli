from ritmelli.sources.video_error import video_error

OF_THE_VIDEO = (
    "ERROR: [youtube] b-4290c1429: Video unavailable",
    "This video is not available",
    "This video is unavailable",
    "This video is private",
    "Private video. Sign in if you've been granted access to this video",
    "Sign in to confirm your age",
    "This video is age-restricted",
    "Age restricted",
    "This video has been removed by the uploader",
    "Blocked on copyright grounds",
)
HELD_BACK = (
    "This content isn't available, try again later",
    "This session is rate-limited",
    "Rate limit",
    "Sign in to confirm you're not a bot",
    "Too many requests",
    "HTTP Error 429:",
)


def test_a_video_that_plays_for_nobody_is_the_fault_of_the_video() -> None:
    assert [text for text in OF_THE_VIDEO if not video_error(text)] == []
    assert not video_error("Requested format is not available")


def test_youtube_holding_back_the_home_ip_wins_over_the_video() -> None:
    held = [f"Video unavailable. {text}" for text in HELD_BACK]
    assert [text for text in held if video_error(text)] == []

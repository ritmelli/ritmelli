from ritmelli.sources.youtube import errors


def test_a_video_that_plays_for_nobody_is_the_fault_of_the_video() -> None:
    assert errors.video_error("ERROR: [youtube] b-4290c1429: Video unavailable")
    assert errors.video_error("Sign in to confirm your age")
    assert errors.video_error("This video is age-restricted")
    assert not errors.video_error("Requested format is not available")


def test_youtube_holding_back_the_home_ip_wins_over_the_video() -> None:
    held = "Video unavailable. This content isn't available, try again later"
    assert not errors.video_error(held)
    assert not errors.video_error("Video unavailable: this session is rate-limited")


def test_the_message_drops_the_tags_keeps_the_id_and_fits_the_screen() -> None:
    tagged = RuntimeError("ERROR: [youtube] abcdefghijk: Video unavailable")
    assert errors.message(tagged) == "abcdefghijk: Video unavailable"
    assert errors.message(RuntimeError("x" * 200)) == "x" * 160
    assert errors.message(ValueError("ERROR: ")) == "ValueError"
    two = RuntimeError("ERROR: [youtube] [abcdefghijk] Got HTTP [403]")
    assert errors.message(two) == "Got HTTP [403]"

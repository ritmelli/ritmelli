from ritmelli.sources.youtube import errors


def test_the_message_drops_the_tags_keeps_the_id_and_fits_the_screen() -> None:
    tagged = RuntimeError("ERROR: [youtube] abcdefghijk: Video unavailable")
    assert errors.message(tagged) == "abcdefghijk: Video unavailable"
    assert errors.message(RuntimeError("x" * 200)) == "x" * 160
    assert errors.message(ValueError("ERROR: ")) == "ValueError"
    two = RuntimeError("ERROR: [youtube] [abcdefghijk] Got HTTP [403]")
    assert errors.message(two) == "Got HTTP [403]"

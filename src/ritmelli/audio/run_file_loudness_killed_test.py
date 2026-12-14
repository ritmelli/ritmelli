from ritmelli.audio import run
from ritmelli.audio.effects import LoadDeck, PrepareTransition
from ritmelli.audio.run_test import A, B, attached
from ritmelli.audio.run_test import detached as detached


def test_a_record_back_before_its_killed_measure_answers_is_measured_again() -> None:
    sound, posted = attached()
    for load in (A, B, A):
        run.load_deck(load, posted.append)
    run.prepare_transition(PrepareTransition(B), posted.append)
    sound.asked[0][1](None)
    for _, done in sound.asked[2:]:
        done(None)
    sound.asked[1][1](None)
    for load in (LoadDeck("c.webm", 0.0, False, None), A):
        run.load_deck(load, posted.append)
    dict(sound.asked)["c.webm"](None)
    streams = [stream for stream, _ in sound.asked]
    measured = ["a.webm", "b.webm", "a.webm", "b.webm", "c.webm", "a.webm"]
    assert (streams, sound.killed) == (measured, ["a.webm", "b.webm", "c.webm"])

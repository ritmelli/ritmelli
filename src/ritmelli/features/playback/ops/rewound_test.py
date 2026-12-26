from ritmelli.audio.effects import SeekDeck
from ritmelli.features.playback.ops.rewound import rewound
from ritmelli.features.playback.state import Anchor, PlaybackState, Track
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import State

ONE = Track("mock:one", "One", 100.0)


def test_the_deck_seeks_to_0_paused_stays_paused_and_ended_plays() -> None:
    paused = State().put(PlaybackState(ONE, "paused", anchor=Anchor(9, 42.0)))
    assert rewound(paused) == (paused, SeekDeck(0.0))
    playing = State().put(PlaybackState(ONE, "playing", anchor=Anchor(9, 100.0)))
    ended = State().put(PlaybackState(ONE, "ended", anchor=Anchor(9, 100.0)))
    assert rewound(ended) == (playing, SeekDeck(0.0))
    burst = paused.put(TransitionState(burst="asked"))
    assert rewound(burst) == (paused.put(TransitionState()), SeekDeck(0.0))

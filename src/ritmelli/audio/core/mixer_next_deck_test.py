from ritmelli.audio.core.mixer_handover_test import TwoDecks
from ritmelli.audio.messages import BLOCK, AudioCommand, Load, Started, Unload


def test_a_load_of_the_next_deck_goes_on_air_after_an_end_or_an_unload() -> None:
    nothing, unload = list[AudioCommand](), [Unload(2, 0)]
    for before in (nothing, unload):
        rig = TwoDecks(Load(1, 0, 1, 0.0))
        rig.mixer.render()
        rig.put(0, 0.125)
        rig.decks[0].end(1, BLOCK)
        assert (rig.heard(2), rig.mixer.on_air) == ([0.125, 0.0], 0)
        rig.inbox.extend([*before, Load(3, 1, 2, 0.0)])
        assert rig.heard(1) == [0.0]
        rig.put(1, 0.25)
        assert (rig.heard(1), rig.mixer.on_air) == ([0.25], 1)
        assert rig.outbox[-1] == Started(3, 4 * BLOCK, 0.0)

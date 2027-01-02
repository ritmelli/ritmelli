import pytest

from ritmelli.kernel import Event
from ritmelli.kernel.effect import executors
from ritmelli.storage import effects

RAIL_OF = {
    effects.SaveSettings: "storage",
    effects.SaveShelf: "storage",
    effects.FindAudio: "storage",
    effects.DeleteAudio: "storage",
    effects.EndUndo: "storage",
    effects.AudioReleased: "storage",
    effects.SavePhones: "storage",
    effects.SaveAlbumTracks: "storage",
    effects.SaveLoudness: "storage",
    effects.SaveTempos: "storage",
}
FEATURE_OF = {
    effects.AudioFound: None,
    effects.AudioMissing: None,
    effects.SaveTurned: "library",
}


@pytest.mark.parametrize("mode", ["mock", "run"])
def test_each_mode_runs_each_effect_of_storage_on_its_rail(mode: str) -> None:
    found = executors(mode, ("ritmelli.storage",))
    assert {effect: each.rail for effect, each in found.items()} == RAIL_OF


def test_each_event_of_storage_belongs_to_its_feature() -> None:
    events = Event.__subclasses__()
    ours = [each for each in events if each.__module__.startswith("ritmelli.storage.")]
    assert {event: event.feature for event in ours} == FEATURE_OF

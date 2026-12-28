import json
from importlib.resources import files
from importlib.resources.abc import Traversable

import pytest

from ritmelli.ports.voice_changer import voice_manifest
from ritmelli.ports.voice_changer.voice_manifest import shipped
from ritmelli.ports.voice_changer.voice_manifest_test import written


def test_the_manifest_of_the_package_reads_and_has_a_voice(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def walk_missed(anchor: str = "importlib.resources") -> Traversable:
        return files(anchor)

    monkeypatch.setattr(voice_manifest, "files", walk_missed)
    assert shipped().voices


@pytest.mark.parametrize("tag", [".", ".."])
def test_the_engine_tag_cannot_name_the_voices_folder_or_its_parent(tag: str) -> None:
    data = written()
    data["voice_engine"]["tag"] = tag
    with pytest.raises(ValueError, match=r"^voice_engine\.tag "):
        voice_manifest.parse(json.dumps(data))

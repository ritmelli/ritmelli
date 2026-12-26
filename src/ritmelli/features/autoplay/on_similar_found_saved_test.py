from dataclasses import replace

from ritmelli.features.autoplay.on_similar_found import similar_found
from ritmelli.features.autoplay.on_similar_found_test import ASKED, similar
from ritmelli.features.autoplay.ops.swap_test import SAVED
from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.sources.effects import SimilarFound


def test_a_new_list_keeps_the_row_of_a_saved_song_of_the_queue() -> None:
    clip, song = similar("Clip0000001", "video"), similar("song0000001")
    cased = similar("clip0000001", "video")
    out = AutoplayState(refused=(cased.hit.ref,), found_of=ASKED.ref)
    listed = SAVED.put(replace(out, found=(cased, clip)))
    after = similar_found(listed, SimilarFound(ASKED, (song,))).state
    assert after[AutoplayState].found == (clip, song)

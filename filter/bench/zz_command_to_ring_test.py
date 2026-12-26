import json
import time

import numpy as np
import pytest
from filter_test import MICROPHONE
from session_voice_test import layout, name, now, opened, session, text  # noqa: F401

from ritmelli.audio.messages import CutVoice
from ritmelli.ports.shared_memory.run import open_existing


@pytest.mark.timeout(120)
def test_from_the_command_to_the_ring(session, layout, name, text):
    fields = {field["name"]: field["offset"] for field in json.loads(text)["MicFxAnel"]["fields"]}
    session.open(MICROPHONE)
    session.share()
    mapped = open_existing(name, layout.size)
    at = fields["pista_reservado"]
    permission = mapped.memory[at : at + 4].view("<u4")
    took = []
    for turn in range(300):
        while not permission[0]:
            time.sleep(0.001)
        time.sleep(0.02 + turn % 7 / 500)
        began = time.perf_counter()
        session.forbid(CutVoice(True))
        while permission[0]:
            time.sleep(0.0002)
        took.append((time.perf_counter() - began) * 1000)
        session.permit(CutVoice(False))
    del permission
    mapped.close()
    print(f"\nfrom the command to the ring, 300 mutes: median {np.median(took):.1f} ms, longest {max(took):.1f} ms")
    print("the five longest:", *(f"{ms:.1f}" for ms in sorted(took)[-5:]))

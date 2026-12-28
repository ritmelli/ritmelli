import sys

from ritmelli.audio.ring import target_of
from ritmelli.ports.win_volume import com, run


def main() -> int:
    com.enter_com()
    active = run._active(run._enumerator(), run.CAPTURE)
    print(f"Windows gives the real list: {len(active)} microphones")
    target = target_of("{2bbe1fa3-cb94-468d-bd1a-f368a02f92a8}")
    assert all(target_of(run._guid(device)) != target for device in active)
    answer = run.MicMute().of(target)
    print(f"MicMute().of(a target no microphone has) = {answer}")
    return 0 if answer is None else 1


if __name__ == "__main__":
    sys.exit(main())

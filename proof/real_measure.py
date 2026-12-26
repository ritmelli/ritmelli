import subprocess
import sys

from ritmelli.audio.ring import target_of
from ritmelli.ports.win_volume import com, run


def main() -> int:
    service = subprocess.run(["sc", "query", "audiosrv"], capture_output=True, timeout=30)
    print(service.stdout.decode("utf-8", "replace").replace("\r", ""))
    com.enter_com()
    enumerator = run._enumerator()
    print(f"the enumerator of Windows: {enumerator}")
    try:
        active = run._active(enumerator, run.CAPTURE)
        print(f"active microphones of the runner: {len(active)}")
        print(f"by name: {list(run.capture_names().values())}")
    except OSError as error:
        print(f"Windows fails the list: {error!r}")
    except Exception as error:
        print(f"Windows fails the list, as {type(error).__name__}: {error}")
    answer = run.MicMute().of(target_of("{2bbe1fa3-cb94-468d-bd1a-f368a02f92a8}"))
    print(f"MicMute().of(a target no microphone has) = {answer}")
    return 0 if answer is None else 1


if __name__ == "__main__":
    sys.exit(main())

from typing import Any

from ritmelli.ports.win_volume.com import enter_com


def rescan(sd: Any) -> None:
    enter_com()
    sd._terminate()
    sd._initialize()

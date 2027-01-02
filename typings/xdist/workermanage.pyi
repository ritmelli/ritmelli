from typing import Any

import pytest
from execnet import Gateway

class WorkerController:
    config: pytest.Config
    gateway: Gateway
    workerinput: dict[str, Any]

def parse_tx_spec_config(config: pytest.Config) -> list[str]: ...

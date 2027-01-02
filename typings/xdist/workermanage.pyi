from typing import Any

import pytest
from execnet import Gateway

class WorkerController:
    config: pytest.Config
    gateway: Gateway
    workerinput: dict[str, Any]
    workeroutput: dict[str, Any]

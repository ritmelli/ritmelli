from collections.abc import Sequence

import pytest

from .workermanage import WorkerController

class EachScheduling:
    config: pytest.Config
    collection_is_completed: bool
    node2collection: dict[WorkerController, list[str]]
    node2pending: dict[WorkerController, list[int]]
    _started: list[WorkerController]
    def __init__(self, config: pytest.Config, log: object = None) -> None: ...
    def add_node_collection(
        self,
        node: WorkerController,
        collection: Sequence[str],
        group_names: Sequence[str | None] | None = None,
    ) -> None: ...

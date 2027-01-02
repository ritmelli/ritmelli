from collections.abc import Mapping
from pathlib import Path
from typing import Any

import onnxruntime
from numpy.typing import NDArray

CARD_PROVIDER = "DmlExecutionProvider"
CPU_PROVIDER = "CPUExecutionProvider"

onnxruntime.disable_telemetry_events()


class NotOnTheCard(Exception):
    pass


class Session:
    def __init__(self, opened: onnxruntime.InferenceSession) -> None:
        self._opened = opened
        self.inputs = tuple(each.name for each in opened.get_inputs())

    def run(self, inputs: Mapping[str, NDArray[Any]]) -> list[NDArray[Any]]:
        onnxruntime.disable_telemetry_events()
        return self._opened.run(None, dict(inputs))


def _open(
    path: Path, chosen: onnxruntime.SessionOptions, providers: list[str]
) -> onnxruntime.InferenceSession:
    onnxruntime.disable_telemetry_events()
    return onnxruntime.InferenceSession(path, chosen, providers=providers)


def options(path: Path, fixed: bool) -> onnxruntime.SessionOptions:
    chosen = onnxruntime.SessionOptions()
    chosen.enable_mem_pattern = False
    chosen.log_severity_level = 3
    if fixed:
        plain = onnxruntime.SessionOptions()
        plain.graph_optimization_level = (
            onnxruntime.GraphOptimizationLevel.ORT_DISABLE_ALL
        )
        model = _open(path, plain, [CPU_PROVIDER])
        sizes = {size for each in model.get_inputs() for size in each.shape}
        for free in sizes:
            if isinstance(free, str):
                chosen.add_free_dimension_override_by_name(free, 1)
    return chosen


def on_card(path: Path, fixed: bool) -> Session:
    opened = _open(path, options(path, fixed), [CARD_PROVIDER, CPU_PROVIDER])
    if (provider := opened.get_providers()[0]) != CARD_PROVIDER:
        raise NotOnTheCard(f"{path.name} opened on {provider}")
    opened.disable_fallback()
    return Session(opened)


def on_cpu(path: Path, threads: int) -> Session | None:
    if not path.exists():
        return None
    chosen = options(path, fixed=False)
    chosen.enable_cpu_mem_arena = False
    chosen.intra_op_num_threads = threads
    chosen.inter_op_num_threads = 1
    chosen.add_session_config_entry("session.intra_op.allow_spinning", "0")
    return Session(_open(path, chosen, [CPU_PROVIDER]))

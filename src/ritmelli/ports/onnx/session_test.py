import runpy
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import onnxruntime
import pytest
from numpy.typing import NDArray
from onnx import TensorProto, helper

from ritmelli.ports.onnx import session

CPU = ["CPUExecutionProvider"]
CARD = ["DmlExecutionProvider", "CPUExecutionProvider"]


def identity(folder: Path) -> Path:
    graph = helper.make_graph(
        [helper.make_node("Identity", ["x"], ["y"])],
        "identity",
        [helper.make_tensor_value_info("x", TensorProto.FLOAT, [1, "T"])],
        [helper.make_tensor_value_info("y", TensorProto.FLOAT, [1, "T"])],
    )
    opset = [helper.make_opsetid("", 17)]
    path = folder / "identity.onnx"
    model = helper.make_model(graph, ir_version=8, opset_imports=opset)
    path.write_bytes(model.SerializeToString())
    return path


class Opened:
    def __init__(self, providers: list[str]) -> None:
        self.providers = providers
        self.asked: list[object] = []

    def __call__(
        self, path: Path, chosen: onnxruntime.SessionOptions, providers: list[str]
    ) -> "Opened":
        self.asked.append(providers)
        return self

    def get_providers(self) -> list[str]:
        return self.providers

    def get_inputs(self) -> list[SimpleNamespace]:
        return [SimpleNamespace(name="x"), SimpleNamespace(name="y")]

    def disable_fallback(self) -> None:
        self.asked.append("disable_fallback")

    def run(
        self, names: None, feed: dict[str, NDArray[np.float32]]
    ) -> list[NDArray[np.float32]]:
        return [feed["x"] + feed["y"]]


def test_a_fixed_model_takes_only_1_in_its_free_dimension(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    probes: list[tuple[object, list[str]]] = []
    real = onnxruntime.InferenceSession

    def probe(
        path: Path, chosen: onnxruntime.SessionOptions, providers: list[str]
    ) -> onnxruntime.InferenceSession:
        probes.append((chosen.graph_optimization_level, providers))
        return real(path, chosen, providers=providers)

    monkeypatch.setattr(onnxruntime, "InferenceSession", probe)
    path = identity(tmp_path)
    chosen = session.options(path, fixed=True)
    assert probes == [(onnxruntime.GraphOptimizationLevel.ORT_DISABLE_ALL, CPU)]
    assert chosen.enable_mem_pattern is False
    assert chosen.log_severity_level == 3
    model = real(path, chosen, providers=CPU)
    with pytest.raises(Exception, match="index: 1 Got: 2 Expected: 1"):
        model.run(None, {"x": np.zeros((1, 2), np.float32)})


def test_a_session_left_on_the_cpu_is_not_on_the_card(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(onnxruntime, "InferenceSession", Opened(CPU))
    with pytest.raises(
        session.NotOnTheCard, match=r"^a\.onnx opened on CPUExecutionProvider$"
    ):
        session.on_card(Path("a.onnx"), fixed=False)


def test_a_session_on_the_card_runs_with_no_fallback_to_the_cpu(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    opened = Opened(CARD)
    monkeypatch.setattr(onnxruntime, "InferenceSession", opened)
    on_card = session.on_card(Path("a.onnx"), fixed=False)
    one = np.ones(2, np.float32)
    assert opened.asked == [CARD, "disable_fallback"]
    assert on_card.inputs == ("x", "y")
    assert on_card.run({"x": one, "y": one * 2})[0].tolist() == [3.0, 3.0]
    with pytest.raises(KeyError, match="y"):
        on_card.run({"x": one})


def test_the_import_turns_the_telemetry_off(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []

    def off() -> None:
        calls.append("off")

    monkeypatch.setattr(onnxruntime, "disable_telemetry_events", off)
    runpy.run_path(session.__file__)
    assert calls == ["off"]


def test_the_telemetry_is_turned_off_again_right_before_each_model_opens(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[object] = []
    real = onnxruntime.InferenceSession

    def off() -> None:
        calls.append("off")

    def probe(
        path: Path, chosen: onnxruntime.SessionOptions, providers: list[str]
    ) -> onnxruntime.InferenceSession:
        calls.append(providers)
        return real(path, chosen, providers=CPU)

    monkeypatch.setattr(onnxruntime, "disable_telemetry_events", off)
    monkeypatch.setattr(onnxruntime, "InferenceSession", probe)
    path = identity(tmp_path)
    session.on_cpu(path, 1)
    with pytest.raises(session.NotOnTheCard):
        session.on_card(path, fixed=True)
    assert calls == ["off", CPU, "off", CPU, "off", CARD]


def test_a_cpu_session_has_no_arena_no_memory_pattern_and_no_spinning(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    opened: list[tuple[onnxruntime.SessionOptions, list[str]]] = []
    real = onnxruntime.InferenceSession

    def probe(
        path: Path, chosen: onnxruntime.SessionOptions, providers: list[str]
    ) -> onnxruntime.InferenceSession:
        opened.append((chosen, providers))
        return real(path, chosen, providers=providers)

    monkeypatch.setattr(onnxruntime, "InferenceSession", probe)
    assert session.on_cpu(tmp_path / "missing.onnx", 2) is None
    on_cpu = session.on_cpu(identity(tmp_path), 2)
    [(chosen, providers)] = opened
    assert providers == CPU
    assert (chosen.enable_cpu_mem_arena, chosen.enable_mem_pattern) == (False, False)
    assert (chosen.intra_op_num_threads, chosen.inter_op_num_threads) == (2, 1)
    assert chosen.get_session_config_entry("session.intra_op.allow_spinning") == "0"
    assert on_cpu is not None
    assert on_cpu.run({"x": np.ones((1, 3), np.float32)})[0].tolist() == [[1, 1, 1]]

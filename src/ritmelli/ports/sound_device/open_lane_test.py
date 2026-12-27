from dataclasses import dataclass
from queue import SimpleQueue
from threading import Event as Flag

from ritmelli.kernel import Command, Emit, Outcome, Result, Role, State, command
from ritmelli.kernel.command import Registry
from ritmelli.kernel.effect import Executor
from ritmelli.kernel.keeper import Keeper
from ritmelli.ports.sound_device.effects import DevicesOpened, OpenDevices


@command(roles={Role.PC}, example={"mic": "Mic"})
@dataclass(frozen=True)
class Open(Command):
    mic: str

    def apply(self, state: State, /) -> Outcome[Result]:
        return Outcome(state, effects=(OpenDevices(self.mic, None),))


def test_the_answer_to_an_open_that_a_newer_one_replaced_is_dropped() -> None:
    told, both_asked = SimpleQueue[str](), Flag()

    def opened(state: State, event: DevicesOpened, /) -> Outcome[Result]:
        told.put(event.mic)
        return Outcome(state)

    def run(effect: OpenDevices, emit: Emit, /) -> None:
        both_asked.wait(1)
        emit(DevicesOpened(effect, effect.mic, None))

    registry = Registry({"open": Open}, (), {("sound_device", DevicesOpened): opened})
    executor = Executor(OpenDevices, "devices", run)
    keeper = Keeper(registry, {OpenDevices: executor}, State())
    keeper.start()
    for mic in ("Mic", "Usb"):
        assert keeper.submit("open", {"mic": mic}, Role.PC, "").result(1).error is None
    both_asked.set()
    first_told = told.get(timeout=1)
    keeper.stop()
    assert first_told == "Usb"

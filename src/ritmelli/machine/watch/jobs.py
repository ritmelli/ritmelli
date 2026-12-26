"""The threads that run the jobs of the app: the box and those of each rail. One goes on
while it takes another job or waits for one, and stands still in a job that does not
end. The box also runs the effects of the rail `sound`, so one that hangs holds it."""

from typing import LiteralString, override

from ritmelli.diagnostics.box import Job, running
from ritmelli.diagnostics.stall import stall
from ritmelli.machine.watch.parts import Part
from ritmelli.machine.watch.tuning import BOX_S, RAIL_S, SOURCES_S

STALLS: dict[str, tuple[LiteralString, float]] = {
    "box": ("stall.box", BOX_S),
    "sound": ("stall.box", BOX_S),
    "storage": ("stall.storage", RAIL_S),
    "general": ("stall.general", RAIL_S),
    "devices": ("stall.devices", RAIL_S),
    "sources": ("stall.sources", SOURCES_S),
}


class JobThread(Part):
    """Its stall says the name of the job, and alone is worth no report."""

    def __init__(self, job: Job, now: float, /) -> None:
        super().__init__(*STALLS[job.rail], self._look, now)
        self._job = job

    def _look(self) -> tuple[bool, int | None]:
        job = running.get(self._job.thread)
        went_on = job != self._job
        self._job = job or self._job
        return went_on, self._job.thread

    @override
    def _tell(self, thread: int | None, lasted: float, /) -> None:
        job = self._job.name
        stall(self._code, opens=False, thread=thread, job=job, seconds=lasted)


class Jobs:
    """Knows a thread from the first job it sees there. They live as long as the app."""

    def __init__(self) -> None:
        self._threads = dict[int, JobThread]()

    def see(self, now: float, /) -> None:
        for job in tuple(running.values()):
            if job.thread not in self._threads:
                self._threads[job.thread] = JobThread(job, now)
        for each in self._threads.values():
            each.see(now)

    def skip(self, now: float, turn: float, /) -> None:
        for each in self._threads.values():
            each.skip(now, turn)

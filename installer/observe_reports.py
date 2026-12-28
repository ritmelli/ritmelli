"""Only for the installed app in the clean machine job's draft data folder."""


def observe_reports():
    import atexit
    import os
    import sys
    import threading
    from pathlib import Path

    if len(sys.argv) != 1 or "LOCALAPPDATA" not in os.environ:
        return
    local = Path(os.environ["LOCALAPPDATA"])
    proof = local / "observe-reports"
    if not proof.is_dir():
        return
    reports = local / "Ritmelli" / "reports"
    seen = set()
    start = threading.Thread.start

    def observe_start(thread):
        if thread.name == "ritmelli-reports":
            seen.add("sender")
        start(thread)
        if thread.name == "health":
            seen.add("health")

    def observe_mkdir(event, args):
        if event == "os.mkdir" and Path(os.fsdecode(args[0])).absolute() == reports:
            seen.add("folder")

    def finish():
        from ritmelli.reports.consent import text

        version = text(Path(sys.executable).parent / "_internal" / "ui")
        if reports.exists():
            seen.add("folder")
        result = " ".join([str(version), *sorted(seen)])
        (proof / f"{os.getpid()}.txt").write_text(result, encoding="ascii")

    threading.Thread.start = observe_start
    sys.addaudithook(observe_mkdir)
    atexit.register(finish)


observe_reports()

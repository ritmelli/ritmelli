"""Send one report file to the test project of Sentry.

    uv run python tools/send_report.py report.json --to test

It prints the status of the answer and the id of the report. The exit code is 0 when
Sentry took the report, 1 when it did not, and 2 when the tool refused to send it.
"""

import argparse
import sys
import time
from pathlib import Path

from ritmelli.reports.destination import DSN
from ritmelli.reports.post import Server
from ritmelli.reports.report import Report
from ritmelli.storage import disk


def report(path: str) -> Report:
    match disk.read(Path(path)):
        case None:
            why = "there is no such file"
        case disk.Unreadable(reason):
            why = reason
        case dict() as data if found := Report.read(data):
            return found
        case _:
            why = "it holds no report"
    raise argparse.ArgumentTypeError(f"{path}: {why}")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("report", type=report)
    parser.add_argument("--to", choices=["test"], required=True)
    args = parser.parse_args()
    status, _ = Server(DSN[args.to]).post(args.report.envelope(time.time()))
    print(status or "no answer", args.report.id)
    return 0 if status == 200 else 1


if __name__ == "__main__":
    sys.exit(main())

"""Send one report file to the test project of Sentry, never to the one of the app.

    uv run python tools/send_report.py report.json --to test

It prints the status of the answer and the id of the report. The exit code is 0 when
Sentry took the report, 1 when it did not, and 2 when nothing was sent.
"""

import argparse
import json
import sys
import time
from pathlib import Path

from ritmelli.reports.destination import DSN
from ritmelli.reports.post import Server
from ritmelli.reports.report import Report


def report(path: str) -> Report:
    try:
        data = Path(path).read_bytes()
    except OSError as error:
        raise argparse.ArgumentTypeError(str(error)) from error
    found = Report.read(json.loads(data))
    if found is None:
        raise ValueError
    return found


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

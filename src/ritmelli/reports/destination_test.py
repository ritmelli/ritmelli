from typing import get_args
from urllib.parse import urlsplit

from ritmelli.machine.build import Channel
from ritmelli.reports.destination import DSN


def test_each_channel_of_a_build_reports_to_a_project_of_its_own() -> None:
    projects = {urlsplit(DSN[each]).path for each in get_args(Channel)}
    assert len(projects) == len(DSN)

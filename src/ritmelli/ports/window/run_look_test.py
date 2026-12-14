import re
from pathlib import Path

from ritmelli.ports.window import run

BASE_CSS = Path(__file__).parents[4] / "ui" / "src" / "base.css"


def test_the_window_opens_on_the_graphite_the_page_paints() -> None:
    css = BASE_CSS.read_text("utf-8")
    graphite = re.findall(r"--graphite:\s*(#[0-9A-Fa-f]{6})\s*;", css)
    assert [color.lower() for color in graphite] == [run.BACKGROUND.lower()]

import ast
import re
from pathlib import Path

FILES = "ui/src/**/*.js"
MADE = re.compile(r'const (\w+) = .*createElement\("canvas"\)')
PLACED = re.compile(
    r"\.(?:append|prepend|after|before|appendChild|replaceWith|replaceChildren)"
    r"\(([^)]*)"
)
HEARD = re.compile(r'(\w+)\.(?:addEventListener\("contextrestored"|oncontextrestored)')
MESSAGE = (
    "{} goes on the page with no contextrestored listener, so the canvas stays blank"
    " when the browser gives it back. Paint it again in a contextrestored listener of"
    " the canvas."
)


def check(_path: Path, _tree: ast.Module, source: str) -> list[tuple[int, str]]:
    placed = {
        name for args in PLACED.findall(source) for name in re.findall(r"\w+", args)
    }
    heard = set(HEARD.findall(source))
    return [
        (source[: made.start()].count("\n") + 1, MESSAGE.format(made[1]))
        for made in MADE.finditer(source)
        if made[1] in placed and made[1] not in heard
    ]

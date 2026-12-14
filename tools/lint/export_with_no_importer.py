import ast
import re
from pathlib import Path

FILES = "ui/src/**/*.js"
IMPORT = re.compile(r"import \{([^}]*)\}")
NAME = re.compile(r"(\w+)(?:\s+as\s+\w+)?")
EXPORT = re.compile(r"(?m)^export (?:const|let|class|(?:async )?function\*?) (\w+)")
MESSAGE = (
    "{} is exported and no other file of ui/src imports it. Drop the export, or"
    " delete it if nothing reads it."
)


def imported(root: Path) -> set[str]:
    lists = [IMPORT.findall(p.read_text("utf-8")) for p in root.glob(FILES)]
    return {name for found in lists for each in found for name in NAME.findall(each)}


IMPORTED = imported(Path(__file__).parents[2])


def check(_path: Path, _tree: ast.Module, source: str) -> list[tuple[int, str]]:
    return [
        (source.count("\n", 0, export.start()) + 1, MESSAGE.format(export[1]))
        for export in EXPORT.finditer(source)
        if export[1] not in IMPORTED
    ]

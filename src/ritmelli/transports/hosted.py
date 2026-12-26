"""The page as files that another place can serve as they are. A script, a style or a
text keeps its name from one version to the next, so they sit in a folder named for the
version: a cache would otherwise serve the old ones under a new index.html."""

import json
from collections.abc import Sequence
from html import escape
from pathlib import Path
from typing import Any

from ritmelli.transports.screen import texts

LEFT_OUT = ("contract.d.ts", "texts.toml")


def _index(ui: Path, version: str, link: str, pictures: Sequence[str] | None, /) -> str:
    page = (ui / "index.html").read_bytes().decode()
    mark = f'<meta name="ritmelli-link" content="{escape(link)}">'
    if pictures is not None:
        pairs = escape(" ".join(pictures))
        mark += f'\n<meta name="ritmelli-pictures" content="{pairs}">'
    for old, new in (("src/", f"{version}/src/"), ("<head>", f"<head>\n{mark}")):
        if old not in page:
            raise ValueError(f"index.html has no {old}")
        page = page.replace(old, new)
    return page


def source_files(root: Path, /) -> list[Path]:
    return [path for path in (root / "src").rglob("*") if path.is_file()]


def files(
    contract: dict[str, Any],
    ui: Path,
    version: str,
    link: str,
    pictures: Sequence[str] | None = None,
    /,
) -> dict[str, bytes]:
    kept = [path for path in source_files(ui) if path.name not in LEFT_OUT]
    versioned = {path.relative_to(ui).as_posix(): path.read_bytes() for path in kept}
    for lang in ("en", "pt"):
        worded = json.dumps(texts(contract, ui, lang))
        versioned[f"texts/{lang}.json"] = worded.encode()
    source = f"https://github.com/ritmelli/ritmelli/tree/v{version}\n"
    return {
        "index.html": _index(ui, version, link, pictures).encode(),
        **{f"{version}/{path}": content for path, content in versioned.items()},
        "LICENSE": (ui.parent / "LICENSE").read_bytes(),
        "SOURCE.txt": source.encode(),
    }

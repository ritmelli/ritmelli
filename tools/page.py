"""Writes the page of the app to a folder that a web server can serve as it is:

    uv run python tools/page.py FOLDER --version 1.2.3 --link link/

FOLDER is new or empty. The version is the one of the tag that this clone is on, which
SOURCE.txt points to. The link is the address, from that of the page, under which the
page will reach the app, so it ends in /."""

import argparse
import sys
from pathlib import Path

import ritmelli.features
from ritmelli.kernel.command import discover
from ritmelli.kernel.contract import contract
from ritmelli.transports.hosted import files
from ritmelli.transports.screen import ui_folder
from ritmelli.update.manifest import parse_version


def folder(text: str) -> Path:
    path = Path(text)
    if path.exists() and (path.is_file() or any(path.iterdir())):
        raise argparse.ArgumentTypeError(f"{text!r} is not an empty folder")
    return path


def version(text: str) -> str:
    return ".".join(map(str, parse_version(text)))


def link(text: str) -> str:
    if not text.endswith("/"):
        raise argparse.ArgumentTypeError(f"{text!r} does not end in /")
    return text


def main(argv: list[str], /) -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=folder)
    parser.add_argument("--version", type=version, required=True)
    parser.add_argument("--link", type=link, required=True)
    given = parser.parse_args(argv)
    built = contract(discover(ritmelli.features))
    page = files(built, ui_folder(), given.version, given.link)
    for path, content in page.items():
        file = given.folder / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(content)


if __name__ == "__main__":
    main(sys.argv[1:])

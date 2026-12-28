import json
import re
from dataclasses import dataclass
from importlib.resources import files
from pathlib import Path
from typing import Any

NAME = re.compile(r"[A-Za-z0-9._-]+")
REPO = re.compile(rf"{NAME.pattern}/{NAME.pattern}")
SHA256 = re.compile(r"[0-9a-f]{64}")


@dataclass
class File:
    name: str
    size: int
    sha256: str


@dataclass
class Release:
    tag: str
    files: tuple[File, ...]


@dataclass
class Voice:
    id: str
    release: Release


@dataclass
class VoiceManifest:
    repo: str
    voice_engine: Release
    voices: tuple[Voice, ...]


def parse(text: str) -> VoiceManifest:
    data = json.loads(text)
    return VoiceManifest(
        _formed(data["repo"], REPO, "repo"),
        _release(data["voice_engine"], "voice_engine"),
        tuple(
            Voice(
                voice["id"],
                _release(voice, f"voices[{n}]"),
            )
            for n, voice in enumerate(data["voices"])
        ),
    )


def shipped() -> VoiceManifest:
    return parse(
        files("ritmelli.ports.voice_changer").joinpath("voices.json").read_text("utf-8")
    )


def releases(manifest: VoiceManifest) -> tuple[Release, ...]:
    return (manifest.voice_engine, *(voice.release for voice in manifest.voices))


def missing(manifest: VoiceManifest, folder: Path) -> list[str]:
    return [
        f"{release.tag}/{file.name}"
        for release in releases(manifest)
        for file in release.files
        if not _complete(folder / release.tag / file.name, file.size)
    ]


def folders(manifest: VoiceManifest, folder: Path) -> tuple[Path, dict[str, Path]]:
    voices = {voice.id: folder / voice.release.tag for voice in manifest.voices}
    return folder / manifest.voice_engine.tag, voices


def _release(data: Any, where: str) -> Release:
    return Release(
        _formed(data["tag"], NAME, f"{where}.tag"),
        tuple(
            _file(each, f"{where}.files[{n}]") for n, each in enumerate(data["files"])
        ),
    )


def _file(data: Any, where: str) -> File:
    return File(
        _formed(data["name"], NAME, f"{where}.name"),
        data["size"],
        _formed(data["sha256"], SHA256, f"{where}.sha256"),
    )


def _complete(path: Path, size: int) -> bool:
    return path.is_file() and path.stat().st_size == size


def _formed(value: object, form: re.Pattern[str], where: str) -> str:
    match value:
        case str() if value not in (".", "..") and form.fullmatch(value):
            return value
        case _:
            raise ValueError(f"{where} of the voice manifest is out of form: {value!r}")

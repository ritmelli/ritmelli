import io
import subprocess
import sys
from types import SimpleNamespace

import check_citations
import pytest

NAMES = {
    "LICENSE": 21,
    "installer/ritmelli.iss": 120,
    "src/ritmelli/machine/mic_setup.py": 140,
    "src/ritmelli/update/client.py": 210,
    "ui/src/pieces/queue/piece.css": 18,
}
DOWNLOAD = "src/ritmelli/update/download.py"
TREES = {
    None: {name: [b"pass"] * size for name, size in NAMES.items()}
    | {
        DOWNLOAD: [b""] * 57
        + [b'def download(url: str | None, sep: str = "\\|") -> None:']
    },
    "v0.7.0": {
        "server.py": [b""] * 2635 + [b'    ap.add_argument("--port", type=int)']
    },
}
MIGRATION = (
    "1. `_migra_registro`, the copy of the old Vitrola registry before any microphone"
    " changes (`microfone.py:1049-1057`, called at `:1084-1085`)."
)


def wrong(body: str) -> list[str]:
    return check_citations.wrong(
        body, lambda tree: list(TREES[tree]), lambda t, n: TREES[t][n]
    )


def test_a_citation_fails_until_it_names_its_code_and_its_tree() -> None:
    body = [
        "- VIVO_OPS, which sent only the stream (`server.py:262` of `v0.7.0`).",
        "The strip (`server.py:467` of `v0.7.0`).",
        MIGRATION.replace("1057`", "1057` at `8cacd23`"),
        "`pastas.py:22` of v0.7.0",
        "`pastas.py:18-19` and `:42-43` of v0.7.0",
        "the cap at `ui/src/pieces/queue/piece.css:18`",
        "the np.convolve of smoothed (`src/ritmelli/audio/transition/ending.py:24`)",
        "the failure branch of `_once` (`run.py:85`)",
        "`installer/third_party.py:55` gives `TERCEIROS.txt` a `beat_this` part",
        "(`src/ritmelli/features/voice/voice_effect.py:46`)",
        "and the mixer measures a paused deck too (`src/ritmelli/audio/core/mixer.py:145-147`)",
    ]
    assert wrong("\n".join(body)) == [
        "line 1: server.py:262: a citation needs for and code",
        "line 2: server.py:467: a citation needs for and code",
        "line 3: microfone.py:1049-1057: a citation needs for and code",
        "line 4: pastas.py:22: a citation needs for and code",
        "line 5: pastas.py:18-19: a group with and needs a path and a for on each range",
        "line 6: ui/src/pieces/queue/piece.css:18: a citation needs for and code",
        "line 7: src/ritmelli/audio/transition/ending.py:24: a citation needs for and code",
        "line 8: run.py:85: a citation needs for and code",
        "line 9: installer/third_party.py:55: a citation needs for and code",
        "line 10: src/ritmelli/features/voice/voice_effect.py:46: a citation needs for and code",
        "line 11: src/ritmelli/audio/core/mixer.py:145-147: a citation needs for and code",
    ]
    drafts = "the draft cited `mic_setup.py:999` of `instala()`\ncited `mic_setup.py:9`"
    assert wrong(f"{drafts}\nrecited `mic_setup.py:9`") == [
        "line 1: mic_setup.py:999: the file has 140 lines",
        "line 3: mic_setup.py:9: a citation needs for and code",
    ]


def test_a_line_past_the_end_of_the_file_fails() -> None:
    body = (
        "`installer/ritmelli.iss:101-120` for `pass`, `update/client.py:24` for `pass`,"
        " `mic_setup.py:121-141` for `pass`"
    )
    assert wrong(body) == ["line 1: mic_setup.py:121-141: the file has 140 lines"]
    assert check_citations.lines("a\r\nb\r\n".encode("utf-16")) == [b"a", b"b"]


def test_the_proof_and_the_review_are_read() -> None:
    planted = "exit 1 (`src/ritmelli/machine/planted_word.py:1` for `MIC_ACTIONS[1]`)"
    quoted = "the cut list cited a path that does not exist for `server.py:2414-2420`"
    assert wrong(f"## Proof\n\n{planted}\n\n## Review\n\n{quoted}") == [
        "line 3: src/ritmelli/machine/planted_word.py:1: no such file at the head",
        "line 7: server.py:2414-2420: a citation needs for and code",
    ]


def test_an_address_a_repo_and_a_line_0_are_not_citations() -> None:
    body = (
        "serves the test manifests on `127.0.0.1:8765` and `example.com:8443`, as"
        " `ritmelli/ritmelli-legado:app/server.py:2414-2420` does, and on"
        " `example.com.:8443`; no file has `server.py:0` or `server.py:2-0`"
    )
    assert wrong(body) == []


def test_the_code_after_for_is_on_the_cited_lines_of_the_cited_tree() -> None:
    hit = f"`{DOWNLOAD}:58` for `sleep`"
    draft = "`server.py:1845-1848` of v0.7.0 for `--port`"
    moved = "`app/server.py:2636` of v0.7.0 for `--port`"
    past = "`server.py:2637` of v0.7.0 for `--no-browser`"
    fixed = "`server.py:2636` of v0.7.0 for `--port`"
    table = f"| 1 | `{DOWNLOAD}:58` for `url: str \\| None` | PASS |"
    reported = "this body cited `comandos.py:11-16` of v0.7.0 for `AVANCO_ESPERA_S`"
    prose = f'`{DOWNLOAD}:58` for `sep: str = "\\|"`'
    body = [hit, draft, moved, past, fixed, table, reported, prose]
    assert wrong("\n".join(body)) == [
        f"line 1: {DOWNLOAD}:58: `sleep` is not on the cited lines",
        "line 2: server.py:1845-1848: `--port` is not on the cited lines",
        "line 3: app/server.py:2636: no such file at v0.7.0",
        "line 4: server.py:2637: the file has 2636 lines",
    ]


def test_a_release_is_cloned_to_be_read_and_a_tree_the_clone_lacks_is_not(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    trees = {("", "head"): {"tools/a.py": b""}}

    def run(
        args: list[str], check: bool, timeout: float, capture_output: bool = False
    ) -> SimpleNamespace:
        assert timeout == 60.0
        if args[1] == "clone":
            assert check and not capture_output
            trees[args[-1], args[-3]] = {"server.py": b"\n--port\n"}
            return SimpleNamespace(stdout=b"")
        assert capture_output and (check or "ls-tree" in args)
        tree, _, name = args[-1].partition(":")
        files = trees.get((args[2] if args[1] == "-C" else "", tree), {})
        if check and not files:
            raise subprocess.CalledProcessError(128, args)
        return SimpleNamespace(stdout=files.get(name, "\n".join(files).encode()))

    body = "`server.py:1` of v0.7.0 for `--port`, `server.py:1` at `abc1234` for `-`"
    monkeypatch.setattr(check_citations, "subprocess", SimpleNamespace(run=run))
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(body.encode())))
    assert check_citations.main("head") == 1
    assert capsys.readouterr().out == (
        "line 1: server.py:1: `--port` is not on the cited lines\n"
    )

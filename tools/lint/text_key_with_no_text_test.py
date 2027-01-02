import ast
import tomllib
from pathlib import Path
from unittest import mock

import pytest
import text_key_with_no_text as rule
from clean_merge_keeps_both_copies_of_a_line_test import plant

REPO = Path(__file__).parents[2]
SHELF = "ui/src/pieces/shelf/piece.js"
PLAY = "ui/src/pieces/play.js"
DEVICES = "ui/src/pieces/devices/piece.js"
SAID = (
    "no texts.toml and no messages.toml has the key {}. Write one that exists, or"
    " add its text."
)
TEXTS = {
    "src/ritmelli/kernel/messages.toml": {41: '["kernel.superseded"]'},
    "ui/src/texts.toml": {1: '["send.no_reply"]'},
    "ui/src/layouts/texts.toml": {1: '["phone.mute"]', 5: '["phone.muted"]'},
    "ui/src/pieces/devices/texts.toml": {
        33: '["devices.line_ready"]',
        37: '["devices.line_not_ready"]',
    },
    "ui/src/pieces/effects/texts.toml": {61: '["effect.voice-changer.name"]'},
    "ui/src/pieces/search/texts.toml": {1: '["search.prompt"]'},
    "ui/src/pieces/shelf/texts.toml": {
        49: '# ["shelf.play_now"]',
        53: '["shelf.play_next"]',
        145: '["shelf.icon"]',
        147: 'pt = "Ícone"',
    },
}
OCCURRENCES = {
    "#1862": (
        SHELF,
        103,
        (
            '${item("now", "play", t("shelf.play_now"))}'
            '${item("next", "plus", t("shelf.play_next"))}'
        ),
        "shelf.play_now",
    ),
    "#2236": (
        PLAY,
        44,
        (
            '  if (!reply.ok && reply.error.key !== "kernel.supersedid")'
            " notice(reply.error);"
        ),
        "kernel.supersedid",
    ),
    "#2645": (
        DEVICES,
        18,
        (
            'const LINES = { off: "devices.line_none", warn: "devices.line_not_ready",'
            ' ok: "devices.line_ready" };'
        ),
        "devices.line_none",
    ),
}
FORMS = {
    "ui/src/layouts/desk.js": {2: 't(on ? "phone.muted" : "phone.unmuted");'},
    "ui/src/main.js": {
        1: 't("effect.voice-changer.nome");',
        3: '[t("shelf.playNext"), t("search.prompt_2")];',
    },
}
NEIGHBOURS = {
    "ui/src/layouts/phone.js": {
        37: '  href: new URL("phone.css", import.meta.url).href,',
    },
    PLAY: {
        5: '/** @import { Reply } from "../send.js" */',
        63: '  if (reply.error.key !== "kernel.superseded") return notice(reply.error);',
    },
    "ui/src/pieces/effects/piece.js": {
        96: "    const key = `effect.${id}.short`;",
        235: '    made("h2", "", t("effect.voice-changer.name"));',
    },
    "ui/src/pieces/search/piece.js": {
        106: '  return Boolean(target.closest("button.line"));',
        107: '  return Boolean(target.closest("search.glass > input"));',
    },
}


def flagged(
    root: Path, scripts: dict[str, dict[int, str]]
) -> list[tuple[str, int, str]]:
    plant(root, TEXTS | scripts)
    with mock.patch.object(rule, "KEYS", rule.keys(root)):
        return [
            (path.relative_to(root).as_posix(), line, message)
            for path in sorted(root.glob(rule.FILES))
            for line, message in rule.check(
                path, ast.parse(""), path.read_text("utf-8")
            )
        ]


@pytest.mark.parametrize("pr", OCCURRENCES)
def test_it_flags_each_occurrence(pr: str, tmp_path: Path) -> None:
    where, line, source, key = OCCURRENCES[pr]
    found = flagged(tmp_path, {where: {line: source}})
    assert found == [(where, line, SAID.format(key))]


def test_each_key_with_no_text_is_flagged_in_any_form(tmp_path: Path) -> None:
    assert flagged(tmp_path, FORMS) == [
        ("ui/src/layouts/desk.js", 2, SAID.format("phone.unmuted")),
        ("ui/src/main.js", 1, SAID.format("effect.voice-changer.nome")),
        ("ui/src/main.js", 3, SAID.format("shelf.playNext")),
        ("ui/src/main.js", 3, SAID.format("search.prompt_2")),
    ]


def test_a_key_with_its_text_and_a_name_that_is_no_key_pass(tmp_path: Path) -> None:
    assert flagged(tmp_path, NEIGHBOURS) == []


def test_it_knows_each_key_of_this_repo() -> None:
    pages, app = REPO / "ui" / "src", REPO / "src"
    files = [*pages.rglob("texts.toml"), *app.rglob("messages.toml")]
    keys = {key for path in files for key in tomllib.loads(path.read_text("utf-8"))}
    assert set().union(*rule.KEYS.values()) == keys != set()

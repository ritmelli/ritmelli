import ast
from pathlib import Path

import no_reply_skips_what_a_refusal_does as rule
import pytest
from run_test import read

SENDER = "ui/src/send.js"
LOCAL = "ui/src/transports/local.js"
REMOTE = "ui/src/transports/remote.js"
TEXTS = "ui/src/texts.js"
DECK = "ui/src/pieces/deck/piece.js"
REJECTING = """\
/** @import { Commands, Message } from "./contract.js" */

/**
 * @typedef {{ok: true, rev: number, data: unknown} | {ok: false, rev: number, error: Message}} Reply
 */

/**
 * @template {keyof Commands} Name
 * @param {Name} name
 * @param {Commands[Name]["args"]} args
 * @returns {Promise<Reply>}
 */
export async function send(name, args) {
  const response = await fetch(`/api/command/${name}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(args),
  });
  return response.json();
}
"""
TEXTS_LOAD = (
    "const reply = await fetch(new URL(`../texts/${lang}.json`, import.meta.url));\n"
)
TRIED = """\
try {
  if (ready) {
    wait();
  }
  fetch(now);
} catch {
  fetch(late);
}
fetch(again);
try {
  done();
} catch {}
class Retry {
  go() { prefetch(next); return fetch(url); }
}
"""


def flagged(path: str, first: int, source: str) -> list[tuple[int, str]]:
    return rule.check(Path(path), ast.parse(""), "\n" * (first - 1) + source)


def test_it_flags_the_fetch_of_the_send_js_each_occurrence_waited_on() -> None:
    sent = flagged(SENDER, 1, REJECTING)
    assert sent == [(14, rule.ELSEWHERE)], "the send.js of #788 and #1015"


@pytest.mark.parametrize("transport", [LOCAL, REMOTE])
def test_a_transport_fetches_only_in_a_try(transport: str) -> None:
    assert flagged(transport, 1, REJECTING) == [(14, rule.UNCAUGHT)]
    assert [line for line, _ in flagged(transport, 1, TRIED)] == [7, 9, 14]


def test_a_piece_that_fetches_by_itself_is_flagged_even_in_a_try() -> None:
    own = 'next.addEventListener("click", () => fetch("/api/command/skip"));\n'
    tried = "try {\n  await fetch(`/api/command/${name}`);\n} catch {}\n"
    assert flagged(DECK, 175, own) == [(175, rule.ELSEWHERE)]
    assert flagged(DECK, 1, tried) == [(2, rule.ELSEWHERE)]


def test_the_texts_pass() -> None:
    assert flagged(TEXTS, 9, TEXTS_LOAD) == []


def test_it_reads_each_transport_and_each_piece_and_no_script_outside_src(
    tmp_path: Path,
) -> None:
    planted = (LOCAL, DECK, "ui/eslint.config.js")
    assert read(rule.FILES, tmp_path, planted) == [DECK, LOCAL]

import re
from pathlib import Path

import pr_body

TOP = "Kind: core\nType 3: the owner's triage picked a lint rule.\n\n## Proof\n\n"
REVIEW = "\n\n## Review\n\nRound 1 on `1234567`: one reviewer.\nNo open findings.\n"
SAID = 'line {}: a local path of a PC, see "Never in the body" in docs/CONTRIBUTING.md'
GUIDE = Path(__file__).parents[1] / "docs" / "CONTRIBUTING.md"


def test_each_path_of_a_pc_fails_on_its_line() -> None:
    proof = (
        r"Output: `No such file or directory: 'C:\\Users\\someone\\ritmelli-next\\x.dll'`.",
        "9. The search for `Mixer7Room`, `MIXER7~1` and the session id: 0 lines.",
        "The runner: `/home/someone/ritmelli-next/tools/pr_body.py`.",
    )
    found = pr_body.broken(TOP + "\n".join(proof) + REVIEW, 1)
    assert found == [SAID.format(n) for n in range(6, 9)]


def test_the_forms_a_body_uses_pass() -> None:
    proof = (
        r"`C:\Users\<user>`.",
        "`python mutate.py HEAD~1`.",
        "`git log 4016471~..HEAD`.",
        "The route `home/tracks` of the phone page.",
    )
    assert pr_body.broken(TOP + "\n".join(proof) + REVIEW, 1) == []


def test_the_message_cites_a_phrase_the_guide_has() -> None:
    cited = re.search(r'see "(.+)" in docs/CONTRIBUTING\.md$', pr_body.ON_A_PC)
    assert cited and cited[1] in GUIDE.read_text("utf-8")

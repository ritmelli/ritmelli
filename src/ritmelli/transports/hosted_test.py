import re
from pathlib import Path

import pytest

from ritmelli.transports import screen
from ritmelli.transports.hosted import files
from ritmelli.transports.screen import ui_folder

INDEX = """<head>
<link href="src/a.css">
</head>
<script src="src/main.js"></script>
"""
MARKED = """<head>
<meta name="ritmelli-link" content="src/&quot;&amp;/">
<link href="1.2.3/src/a.css">
</head>
<script src="1.2.3/src/main.js"></script>
"""
PICTURES = (
    "https://a.example/=src/ https://b.example/c/=d&quot;=&amp;/"
    " https://b.example/C/=d&quot;=&amp;/"
)


def planted(root: Path) -> Path:
    tree = {
        "LICENSE": b"the license\n",
        "ui/index.html": INDEX.encode(),
        "ui/src/contract.d.ts": b"export interface State {}\n",
        "ui/src/main.js": b"start();\n",
        "ui/src/deck/face.woff2": b"\xff\x00\r\n",
        "ui/src/deck/texts.toml": '["deck.next"]\nen = "Next"\npt = "Próxima"\n'.encode(),
    }
    for path, content in tree.items():
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_bytes(content)
    return root / "ui"


def test_the_page_has_its_link_and_a_folder_of_its_version_with_the_sources_and_the_texts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(screen, "effects", lambda: ())
    contract = {"messages": {"queue.empty": {"en": "Empty", "pt": "Vazia"}}}
    assert files(contract, planted(tmp_path), "1.2.3", 'src/"&/') == {
        "index.html": MARKED.encode(),
        "1.2.3/src/main.js": b"start();\n",
        "1.2.3/src/deck/face.woff2": b"\xff\x00\r\n",
        "1.2.3/texts/en.json": b'{"queue.empty": "Empty", "deck.next": "Next"}',
        "1.2.3/texts/pt.json": b'{"queue.empty": "Vazia", "deck.next": "Pr\\u00f3xima"}',
        "LICENSE": b"the license\n",
        "SOURCE.txt": b"https://github.com/ritmelli/ritmelli/tree/v1.2.3\n",
    }


def test_the_pairs_of_the_pictures_are_one_mark_after_the_link(tmp_path: Path) -> None:
    ui = planted(tmp_path)
    pairs = (
        "https://a.example/=src/",
        'https://b.example/c/=d"=&/',
        'https://b.example/C/=d"=&/',
    )
    page = files({"messages": {}}, ui, "1.2.3", 'src/"&/', pairs)
    mark = f'<meta name="ritmelli-pictures" content="{PICTURES}">\n<link'
    assert page["index.html"].decode() == MARKED.replace("<link", mark)
    page = files({"messages": {}}, ui, "1.2.3", 'src/"&/', pairs[:1])
    mark = f'<meta name="ritmelli-pictures" content="{pairs[0]}">\n<link'
    assert page["index.html"].decode() == MARKED.replace("<link", mark)


@pytest.mark.parametrize("lost", ["<head>", "src/"])
def test_an_index_with_no_place_for_the_link_or_no_source_is_an_error(
    tmp_path: Path, lost: str
) -> None:
    ui = planted(tmp_path)
    (ui / "index.html").write_text(INDEX.replace(lost, ""), "utf-8")
    with pytest.raises(ValueError, match=f"^index.html has no {lost}$"):
        files({"messages": {}}, ui, "1.2.3", "link/")


def test_each_address_in_the_index_of_the_app_is_a_file_of_the_page() -> None:
    page = files({"messages": {}}, ui_folder(), "1.2.3", "link/")
    addresses = re.findall(r'(?:href|src)="([^"]*)"', page["index.html"].decode())
    assert "1.2.3/src/main.js" in addresses
    assert [each for each in addresses if each not in page] == []

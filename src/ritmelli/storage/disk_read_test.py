from pathlib import Path

from ritmelli.storage import disk


def test_a_missing_file_reads_as_none(tmp_path: Path) -> None:
    assert disk.read(tmp_path / "shelf.json") is None


def test_a_cut_file_is_unreadable(tmp_path: Path) -> None:
    target = tmp_path / "shelf.json"
    target.write_bytes(b'{"records": [1,\r')
    reason = "Expecting value: line 2 column 1 (char 16)"
    assert disk.read(target) == disk.Unreadable(reason)


def test_a_byte_out_of_utf_8_is_unreadable(tmp_path: Path) -> None:
    target = tmp_path / "library.json"
    target.write_bytes(b'[{"title": "\xff"}]')
    reason = "'utf-8' codec can't decode byte 0xff in position 12: invalid start byte"
    assert disk.read(target) == disk.Unreadable(reason)


def test_a_file_of_null_is_unreadable_and_not_missing(tmp_path: Path) -> None:
    target = tmp_path / "phones.json"
    target.write_bytes(b"null")
    assert disk.read(target) == disk.Unreadable("its JSON is null")


def test_a_folder_in_place_of_the_file_is_unreadable(tmp_path: Path) -> None:
    unread = disk.read(tmp_path)
    assert isinstance(unread, disk.Unreadable) and tmp_path.name in unread.reason


def test_a_file_as_v0_7_0_writes_it_reads_back(tmp_path: Path) -> None:
    target = tmp_path / "library.json"
    target.write_bytes(
        '[\r\n {\r\n  "title": "Café",\r\n  "plays": 2\r\n }\r\n]'.encode()
    )
    assert disk.read(target) == [{"title": "Café", "plays": 2}]

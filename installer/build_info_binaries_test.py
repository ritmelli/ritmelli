from pathlib import Path
from typing import Any

import build_info
import pytest
from build_info_test import DIST, frozen
from build_info_test import described as described

from ritmelli.machine.dll_identity_test import DEBUG_ID, POGO, SIZE, STAMP, dll

LIST = "ritmelli/_internal/modules.txt"
NO_PDB = "has no debug id, so no .pdb gives the line of its crash"


def test_the_build_names_each_filter_dll_by_its_identity(
    tmp_path: Path, described: dict[str, Any]
) -> None:
    built = build_info.build_info(described, frozen(tmp_path))
    assert built["filter"] == {
        "micfx.dll": {"stamp": STAMP, "size": SIZE, "debug_id": DEBUG_ID},
        "voz.dll": {"stamp": 7, "size": SIZE, "debug_id": DEBUG_ID},
    }


@pytest.mark.parametrize(
    ("file", "data", "named"),
    [
        ("ritmelli/_internal/microfone/voz.dll", dll(POGO), f"voz.dll {NO_PDB}"),
        ("ritmelli/_internal/microfone/micfx.dll", b"no DLL", f"micfx.dll {NO_PDB}"),
        (
            "ritmelli/_internal/lib/extra.DLL",
            b"",
            "not in modules.txt: ['extra.DLL']; only in modules.txt: []",
        ),
        (
            LIST,
            DIST[LIST] + b"\nlost.dll",
            "not in modules.txt: []; only in modules.txt: ['lost.dll']",
        ),
    ],
)
def test_a_dll_with_no_debug_id_or_a_wrong_list_of_binaries_exits_naming_it(
    tmp_path: Path, described: dict[str, Any], file: str, data: bytes, named: str
) -> None:
    with pytest.raises(SystemExit) as exited:
        build_info.build_info(described, frozen(tmp_path, **{file: data}))
    assert exited.value.code == named

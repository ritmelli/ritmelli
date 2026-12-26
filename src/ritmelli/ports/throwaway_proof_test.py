import io
import os
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

import pytest

SHA = "19599c3a177e6420c061a473b5aa63d1bc73c925"
MEASURES = (
    [sys.executable, "proof/handles_measure.py"],
    [sys.executable, "proof/handles_measure.py", "proof/main"],
    [sys.executable, "proof/handles_measure.py", "proof/held"],
    [sys.executable, "proof/headphones_measure.py"],
)
HELPERS = f"https://codeload.github.com/LABSN/sound-ci-helpers/zip/{SHA}"


@pytest.mark.skipif(sys.platform != "win32", reason="Windows audio devices")
@pytest.mark.timeout(480)
def test_the_measure_on_a_virtual_cable(tmp_path: Path) -> None:
    with urllib.request.urlopen(HELPERS) as answer:
        zipfile.ZipFile(io.BytesIO(answer.read())).extractall(tmp_path)
    setup = tmp_path / f"sound-ci-helpers-{SHA}" / "windows" / "setup_sound.ps1"
    shell = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File"]
    root = Path(__file__).parents[3]
    env = os.environ | {"PYTHONUTF8": "1", "PYTHONPATH": str(root / "src")}
    env = {key: each for key, each in env.items() if key.upper() != "PSMODULEPATH"}
    said: list[str] = []
    for argv in ([*shell, str(setup)], *MEASURES):
        done = subprocess.run(
            argv,
            cwd=root,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=180,
        )
        said.append(f"{argv[-2:]} exited with {done.returncode}\n{done.stdout}")
    pytest.fail("MEASURED\n" + "\n".join(said), pytrace=False)

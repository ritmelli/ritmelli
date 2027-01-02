import subprocess
import sys

import pytest

SHELF = ("-m", "pytest", "-v", "-p", "no:cacheprovider", "src/ritmelli/storage/shelf")


@pytest.mark.timeout(300)
@pytest.mark.parametrize("argv", [SHELF, ("old_file_proof.py",)])
def test_the_proof(argv: tuple[str, ...], capsys: pytest.CaptureFixture[str]) -> None:
    done = subprocess.run(
        [sys.executable, *argv],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        check=False,
    )
    with capsys.disabled():
        print(f"\nPROOF $ python {' '.join(argv)}")
        for line in done.stdout.decode("utf-8", "replace").splitlines():
            print(f"PROOF {line}")
        print(f"PROOF exit={done.returncode}")
    assert done.returncode == 0

uv run python - <<'PY'
from pathlib import Path
from tempfile import TemporaryDirectory

from ritmelli.features.telemetry.state import TelemetryState
from ritmelli.reports.consent import TEXTS, text
from ritmelli.reports.installation import Installation

YES = TelemetryState("on", "3")

with TemporaryDirectory() as folder:
    page = Path(folder)
    file = page / TEXTS
    file.parent.mkdir(parents=True)
    installation = Installation(page)
    installation.draw()
    for pt in "3723":
        file.write_text(f'["usage.version"]\nen = "3"\npt = "{pt}"\n')
        shown = text(page)
        print("English 3, Portuguese", pt, "| may:", installation.may(YES, shown))
PY

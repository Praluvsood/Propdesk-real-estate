import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_experiment_script_creates_report_under_one_minute():
    report = ROOT / "docs" / "experiments.md"
    result = subprocess.run(
        [sys.executable, "-m", "propdesk.experiments"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    )
    assert report.is_file()
    content = report.read_text(encoding="utf-8")
    assert all(section in content for section in ("(a) Coefficient recovery", "(b) MAE", "(c) MAE", "(d) Per-locality"))
    assert "Canal View" in content
    assert "Wrote docs/experiments.md" in result.stdout

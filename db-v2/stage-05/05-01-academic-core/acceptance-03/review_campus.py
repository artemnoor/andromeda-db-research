"""Run the historical fixture unchanged, adding a field policy in its disposable DB."""

import runpy
import tempfile
from pathlib import Path


def main():
    here = Path(__file__).resolve().parent
    original = here.parent / "evolution-03/campus"
    with tempfile.TemporaryDirectory() as work:
        script = Path(work) / "experiment.py"
        script.write_bytes((original / "experiment.py").read_bytes())
        script.with_name("adapter.sql").write_bytes(
            (original / "adapter.sql").read_bytes()
            + b"\n"
            + (here / "review_campus.sql").read_bytes()
        )
        runpy.run_path(str(script), run_name="__main__")


if __name__ == "__main__":
    main()

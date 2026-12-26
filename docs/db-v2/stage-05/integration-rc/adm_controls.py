"""Run the original 05.2.3 controls against the installed SDK after repository split."""

from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

HERE = Path(__file__).resolve().parent


def main():
    entry = HERE.parent / "05-02-03-adm" / "cross_check.py"
    spec = spec_from_file_location("adm_cross_check", entry)
    prior = module_from_spec(spec)
    spec.loader.exec_module(prior)
    # The published historical harness expects Stage 02/03 below docs/db-v2.
    # Preserve the script and point just the data root at its published location.
    prior.DB = HERE.parents[3] / "db-v2"
    prior.cross_check(None)


if __name__ == "__main__":
    main()

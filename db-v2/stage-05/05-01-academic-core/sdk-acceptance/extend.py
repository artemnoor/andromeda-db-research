"""Exercise declarative extension using only installed user-facing SDK operations."""

from pathlib import Path
from tempfile import TemporaryDirectory

from andromeda_db2.extensions import (
    Bundle,
    ContractError,
    compare_schemas,
    init_project,
    preview_project,
    render_json,
)

HERE = Path(__file__).resolve().parent
TABLE = """
[[tables]]
file = "packages.csv"
kind = "ext_package"
key = "Место"
key_field = "label"
[tables.fields]
cargo = {column = "Партия", source = "loads.csv"}
mass = {column = "Масса", type = "decimal", min = 0.000000000000000001}
"""

RULE = """
[[rules]]
op = "budget"
name = "packing"
kind = "ext_package"
via = "cargo"
amount = "mass"
limit = "mass"
"""


def main():
    with TemporaryDirectory() as temp:
        root = Path(temp)
        inputs = root / "inputs"
        inputs.mkdir()
        for source in HERE.glob("*.csv"):
            (inputs / source.name).write_bytes(source.read_bytes())
        for name, extra in (("tables", TABLE), ("rules", RULE)):
            path = HERE / (name + ".toml")
            (root / path.name).write_text(
                path.read_text(encoding="utf-8") + "\n" + extra, encoding="utf-8"
            )
        original = root / "original"
        candidate = root / "candidate"
        init_project(HERE / "tables.toml", original, rules=HERE / "rules.toml")
        packages = inputs / "packages.csv"
        header = "Место,Партия,Масса\n"
        packages.write_text(header + "P1,L1,1\n", encoding="utf-8")
        report = init_project(
            root / "tables.toml", candidate, input_dir=inputs, rules=root / "rules.toml"
        )
        assert (
            report["rows"] == 24
            and report["rules"] == 8
            and not report["generated_fields"]
        )
        changes = compare_schemas(
            Bundle.load(original / "contracts"), Bundle.load(candidate / "contracts")
        )
        assert changes["added"] == ["ext_package"]
        assert not any(
            changes[key] for key in ("changed", "removed", "conflicts", "prerequisites")
        )
        assert not any(
            (original / "contracts" / p.name).read_bytes() != p.read_bytes()
            for p in (candidate / "contracts").glob("*.json")
            if not p.name.startswith("ext_package.")
        )
        # Exactly 5.000000000000000001 in total. Move just the last unit above it.
        prefix = header + "".join(f"P{n},L1,0.0005\n" for n in range(1, 10000))

        def evaluate(units):
            packages.write_text(
                prefix + f"P10000,L1,0.00050000000000000{units}\n", encoding="utf-8"
            )
            return preview_project(candidate, inputs)

        result = evaluate(1)
        assert result["rows"] == 10023 and result["versions"]["ext_package@1"] == 10000
        try:
            evaluate(2)
        except ContractError as error:
            assert "packing" in str(error) and "exceeds budget" in str(error)
        else:
            raise AssertionError("excess mass accepted")
        print(
            render_json(
                {"changes": changes, "preview": result, "excess_rejected": True}
            )
        )


if __name__ == "__main__":
    main()

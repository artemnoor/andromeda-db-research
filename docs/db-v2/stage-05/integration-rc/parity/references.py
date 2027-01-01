"""Recheck the original Stage 03 field audit on RC, keeping its pins intact."""

import argparse
import hashlib
import json
import runpy
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
OLD = HERE.parent / "independent/scope5"
AUDIT = runpy.run_path(str(OLD / "validate.py"))
check, read = AUDIT["check"], AUDIT["source"]
ENGINE = "P/backend/db_v2/andromeda_db2/adm/reference/requirement_engine.py#"
LIFETIME = "P/backend/db_v2/tests/test_compat.py#"
PORTAL = "P/backend/db_v2/andromeda_db2/sql/0025_portal.sql#"
ADM_TEST = "P/backend/db_v2/tests/test_adm.py#"
SEATS = "P/backend/db_v2/andromeda_db2/adm/engine.py#"
CLASSIFY = "R/docs/db-v2/stage-05/integration-rc/parity/postgres.py#"
RELOCATED = {
    # The migration head fixture adds one import before these controls.
    "P/backend/db_v2/tests/test_curriculum_career.py#L90": "L91",
    "P/backend/db_v2/tests/test_curriculum_career.py#L102-L108": "L103-L109",
    # Register the version and its categories in one transaction (0034).
    CLASSIFY + "L366-L375": "L367-L376",
    CLASSIFY + "L345-L375": "L345-L376",
    # The identifier of the classifier check moved by one import line.
    "P/backend/db_v2/tests/test_m3_academic.py#L134": "L135",
    # RC10 applies proof and query scoping to both implicit and explicit filters.
    "P/backend/db_v2/andromeda_db2/adm/reference/place_aggregation.py#L61-L67": "L60-L72",
    "P/backend/db_v2/andromeda_db2/adm/reference/proof.py#L124-L151": "L131-L196",
    "P/backend/db_v2/andromeda_db2/adm/reference/proof.py#L168-L177": "L199-L209",
    # Preserve query aliases (0034), validate completeness and coverage (RC10).
    SEATS + "L81-L85": "L75-L105",
    SEATS + "L99-L108": "L107-L121",
    SEATS + "L105-L135": "L113-L155",
    "P/backend/db_v2/tests/test_0513_extensions.py#L149": "L150",
    ADM_TEST + "L78": "L79",
    ADM_TEST + "L95": "L96",
    ADM_TEST + "L126": "L127",
    ADM_TEST + "L264": "L272",
    # Review decisions now pin owners by card as well as payload and actor.
    PORTAL + "L772-L794": "L836-L860",
    PORTAL + "L779-L794": "L841-L860",
    PORTAL + "L782-L794": "L845-L860",
    PORTAL + "L791-L794": "L857-L860",
    # Validate applicant category, typed explicit facts, subject and node
    # context, then the returned evidence. See scope6 for revised verdicts.
    ENGINE + "L337-L347": "L377-L387",
    ENGINE + "L519-L533": "L637-L651",
    ENGINE + "L537-L539": "L658-L698",
    ENGINE + "L562-L568": "L703-L709",
    ENGINE + "L704-L725": "L819-L839",
    ENGINE + "L705-L725": "L819-L839",
    ENGINE + "L809-L818": "L907-L916",
    LIFETIME + "L152": "L159",
    LIFETIME + "L189-L203": "L196-L210",
}


def assess(product):
    subjects, ncases = AUDIT["check_baseline"](product)
    scope = {
        k: v
        for k, v in subjects.items()
        if not v["logical_id"].startswith(("car.", "prv."))
    }
    missing = {k for k, v in scope.items() if v["kind"] == "unmapped"}
    expected = json.loads(read(OLD / "evidence.json"))
    check(len(missing) == 170 and len(expected) == 183, "scope")
    delta, visited = {}, set()
    anchors = Counter()
    for name, keys in (("mapping", missing), ("cautions", AUDIT["CAUTIONS"])):
        rows = AUDIT["index"](
            AUDIT["rows"](OLD / (name + ".csv")), "source_attribute_id"
        )
        check(rows.keys() == keys and not visited.intersection(keys), "coverage")
        for key, row in rows.items():
            check(list(row) == AUDIT["HEADER"], "columns")
            check(all(row[k] == scope[key][k] for k in AUDIT["KEY"]), "identity")
            refs = row["evidence"].split(";")
            if row["nearby_case"]:
                refs.append(row["nearby_case"])
            updated = []
            for ref in refs:
                if ref in RELOCATED:
                    anchors[ref] += 1
                    ref = ref.split("#")[0] + "#" + RELOCATED[ref]
                updated.append(ref)
            contents = [*row.values(), *[AUDIT["excerpt"](x, product) for x in updated]]
            digest = hashlib.sha256(
                json.dumps(contents, ensure_ascii=False).encode()
            ).hexdigest()
            if refs == updated:
                check(digest == expected[key], "unreviewed_change_" + key)
            else:
                delta[key] = {
                    "current": updated,
                    "sha256": digest,
                    "previous": expected[key],
                }
            visited.add(key)
    check(visited == expected.keys() and anchors.keys() == RELOCATED.keys(), "anchors")
    check(len(delta) == 114, "unexpected_remap")
    return {
        "baseline_cases": ncases,
        "reviewed_fields": len(visited),
        "unchanged": len(visited) - len(delta),
        "remapped": delta,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--product", type=Path, required=True)
    data = assess(parser.parse_args().product.resolve(strict=True))
    check(data == json.loads(read(HERE / "references.json")), "changed_RC_references")
    print(json.dumps({"ok": True, **data}, sort_keys=True))

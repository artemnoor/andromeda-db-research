"""Replay a reviewed model candidate for CDE section 15. No external model call."""

import json
import sys
from dataclasses import replace
from datetime import date, datetime
from hashlib import sha256
from pathlib import Path
from runpy import run_path

import psycopg
import pymupdf as fitz
import pytest
from andromeda_db2 import operations_publication as pub
from andromeda_db2.extensions import (
    Bundle,
    Contract,
    ContractError,
    Item,
    Writer,
    compare_schemas,
    value_at,
)

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "extension"))
from registration import approve_first, verify_bindings

RELEASE = run_path(str(Path(__file__).resolve().parents[2] / "release_contract.py"))[
    "RELEASE"
]
ROOT = Path(__file__).parent
ESTIMATE = Contract.load(ROOT / "estimate.toml")
CHECKED = "7374ba634ff54e6c1da49aece1f4288b11466c81f7a0aa124cfdb2188b57abac"
FIELDS = ("programme_self", "programme_emjmd", "partner_self", "partner_emjmd")


def check(data, payload):
    # The PDF text stream places the fourth intake *after* the duration list.
    # Check location, independent of order in that stream.
    with fitz.open(stream=payload, filetype="pdf") as doc:
        page = doc[25]
        words = page.get_text("words")
        assert "STUDENT INTAKES AND ESTIMATED NUMBERS" in page.get_text()

        def row(y):
            return [
                int(s)
                for x, t, z, q, s, *_ in sorted(words)
                if x > 150 and abs(t - y) <= 3 and s.isdigit()
            ]

        programme, partner, subtotals, totals = map(row, (411, 438, 458, 477))
        assert programme[8:] == [8, 14, 22] and partner[8:] == [9, 44, 53]
        assert subtotals == [a + b for a, b in zip(programme, partner, strict=True)]
        assert subtotals[-3:] == [17, 58, 75] and totals == [15, 20, 20, 20, 75]
        assert row(338) == [30]
        if data["ceiling_per_intake"] != 30 or data["meaning"] != "planned_estimate":
            raise ValueError("not a count of actual enrolments")
        if data["totals"] != totals[:4] or data["unit"] != "students":
            raise ValueError("total or unit differs")
        if data["sha256"] != sha256(payload).hexdigest() or (
            data["page"],
            data["section"],
        ) != (26, 15):
            raise ValueError("evidence mismatch")
        for key, source in zip(
            FIELDS, (programme, programme, partner, partner), strict=True
        ):
            parity = int(key.endswith("emjmd"))
            if data[key] != source[parity:8:2] or sum(data[key]) != source[8 + parity]:
                raise ValueError("cell mismatch")
        for n, total in enumerate(data["totals"]):
            if sum(data[key][n] for key in FIELDS) != total or total > 30:
                raise ValueError("column mismatch")


def assess():
    current = Bundle([ESTIMATE])
    proposed = ESTIMATE.spec()
    proposed["version"] = 2
    proposed["fields"]["review_note"] = {
        "type": "text",
        "required": False,
        "max_length": 120,
    }
    preview = compare_schemas(current, Bundle([ESTIMATE, Contract(proposed)]))
    assert not preview["conflicts"] and preview["changed"][0]["fields"] == [
        "review_note"
    ]
    proposed["fields"]["partner_self"] = {"type": "text", "max_length": 16}
    with pytest.raises(ContractError, match="Incompatible field changes: partner_self"):
        Bundle([ESTIMATE, Contract(proposed)])

    return {"optional_field_preview": True, "integer_to_text_blocked": True}


def replay(
    db,
    payload,
    oid,
    roles,
    edition,
    artifact,
    agreement,
    cohorts,
    spans,
    partners,
    observed,
):
    raw = (ROOT / "candidate.json").read_bytes().replace(b"\r\n", b"\n")
    draft = json.loads(raw)
    et, it, rt, reader = (
        roles[k]["token"] for k in ("editor", "importer", "reviewer", "reader")
    )
    with db.admin() as a:
        assert a.execute(
            "SELECT version_num FROM db2_meta.alembic_version_db2"
        ).fetchone() == (RELEASE.head,)
        a.execute("SET ROLE andromeda_db2_owner")
        digest = ESTIMATE.install(a)
        a.commit()
    with (
        db.connect("importer", autocommit=True) as i,
        db.connect("editor", autocommit=True) as e,
        db.connect("reviewer", autocommit=True) as r,
    ):
        candidate = i.execute(
            """select prv.record_observation(%s,%s,%s,%s,'page','26 section 15',%s,'cde-draft',
                'other',%s,'ok','unverified','codex-gpt6-visual-v1')""",
            (it, oid, artifact, edition, raw.decode(), observed),
        ).fetchone()[0]
        if sha256(raw).hexdigest() != CHECKED:
            raise ValueError("candidate not independently reviewed")
        check(draft, payload)
        assert draft["intakes"] == [s[0] for s in spans.values()]
        for bad in [
            dict(draft, meaning="actual"),
            dict(draft, programme_self=[2, 1, 2, 3]),
            dict(draft, page=27),
            dict(draft, unit="places"),
        ]:
            with pytest.raises(ValueError):
                check(bad, payload)
        with db.admin() as a:
            assert a.execute(
                "select epistemic_status from prv.observation where id=%s", (candidate,)
            ).fetchone() == ("unverified",)
            assert not a.execute("select 1 from ext.ext_intake_estimate_v1").fetchone()
        rows = []
        for n, (y, (lo, hi)) in enumerate(spans.items()):
            fields = {k: draft[k][n] for k in FIELDS}
            fields.update(
                {k: draft[k] for k in ("unit", "meaning", "ceiling_per_intake")}
            )
            obs = i.execute(
                """select prv.record_observation(%s,%s,%s,%s,'page',%s,%s,%s,'parser',%s,
                'ok','known','cde-coordinates-v1')""",
                (
                    it,
                    oid,
                    artifact,
                    edition,
                    f"26 section 15 intake {n + 1}",
                    json.dumps(fields),
                    f"estimate-{y}",
                    observed,
                ),
            ).fetchone()[0]
            decision = r.execute(
                """select gov.create_decision(%s,%s,'accept',ARRAY['ext_intake_estimate']::text[],%s,
                    '{}'::text[],NULL,NULL,%s)""",
                (
                    rt,
                    oid,
                    f"Historical test only. Two agent readings plus PDF coordinate checks. Candidate {candidate} digest {CHECKED}, no actual counts",
                    f"estimate-{y}",
                ),
            ).fetchone()[0]
            fields.update(agreement=agreement, intake=cohorts[y])
            rows.append(
                Item(
                    ESTIMATE,
                    "intake-" + str(y),
                    fields,
                    obs,
                    decision,
                    valid_from=date.fromisoformat(lo),
                    valid_to=date.fromisoformat(hi),
                    partners=tuple(partners),
                )
            )
        writer = Writer(oid, e, et, i, it)
        first = rows[0]
        for field, value in (
            ("unit", "places"),
            ("meaning", "actual"),
            ("partner_self", -1),
            ("programme_self", True),
        ):
            with pytest.raises(ContractError):
                writer.write(
                    [replace(first, fields=dict(first.fields, **{field: value}))]
                )
        definitions = []
        with db.connect("reader", autocommit=True) as rd:
            for owner in [oid, *partners]:
                if definitions:
                    # Even a lead decision plus one partner cannot bind the third owner.
                    with pytest.raises(psycopg.Error, match="definition_not_approved"):
                        writer.write(rows)
                    with db.admin() as a:
                        assert not a.execute(
                            "SELECT 1 FROM ext.ext_intake_estimate_v1"
                        ).fetchone()
                definitions.append(
                    approve_first(
                        ESTIMATE,
                        digest,
                        owner,
                        (r, rt),
                        (rd, reader),
                        "relation_type",
                        "Оценка плановой численности по соглашению и набору, не факт зачисления",
                    )
                )
        assert len({d["decision_id"] for d in definitions}) == 3
        versions = writer.write(rows)
        assert len(versions) == 4 and writer.write(list(reversed(rows))) == versions
        with db.admin() as a:
            bound = verify_bindings(
                a, ((row, definitions) for row in versions.values())
            )
            assert bound == 12
        release = pub.publish_release(
            e,
            et,
            r,
            rt,
            oid,
            ESTIMATE.channel,
            "intake-estimates",
            valid_on=date(2021, 10, 1),
            policy_key=ESTIMATE.kind,
        )
        assert release["validation"]["status"] == "passed", release["validation"][
            "errors"
        ]
        assert release["entry_counts"][ESTIMATE.kind] == 2
        with db.connect("reader", autocommit=True) as rd:
            assert pub.verify_release(rd, reader, release["release_id"])["valid"]
            returned = []
            for row in rows:
                ref = versions[row.key]
                answer = value_at(
                    rd,
                    reader,
                    ESTIMATE.kind,
                    ref["entity_id"],
                    valid_on=row.valid_from,
                    known_at=datetime.fromisoformat(ref["recorded_at"]),
                )
                assert answer["version_id"] == ref["version_id"]
                values = answer["canonical_json"]["fields"]
                assert all(values[key] == value for key, value in row.fields.items())
                returned.append(sum(values[key] for key in FIELDS))
            assert returned == draft["totals"]
    return dict(
        assess(),
        candidate_sha256=CHECKED,
        unverified_before_review=True,
        observations=4,
        owner_definitions=len(definitions),
        definition_bindings=bound,
        missing_partner_denials=2,
        returned_estimates=returned,
        synthetic_invalid=8,
        verified_2021_10_01=release["entry_counts"],
    )

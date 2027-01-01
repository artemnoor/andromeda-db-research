"""Verify every API release pointer, source and normalized pre-optimization response."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from andromeda_db2.sandbox import need

HERE = Path(__file__).resolve().parent


def norm(value):
    # These fields were added after the initial wire response. Their values
    # are checked separately against the independently queried database.
    omit = (
        "review_decision_id",
        "program_version_id",
        "direction_version_id",
        "implementation_version_id",
        "curriculum_release",
        "exams",
        "manifest_sha256",
    )
    if type(value) is str and re.fullmatch(
        r"[a-f\d]{8}-(?:[a-f\d]{4}-){3}[a-f\d]{12}", value
    ):
        return "uuid"
    if type(value) is list:
        return [norm(x) for x in value]
    if type(value) is dict:
        return {
            k: norm(v)
            for k, v in value.items()
            if k not in omit and not (k == "route" and v is None)
        }
    return value


def digest(card):
    return hashlib.sha256(
        json.dumps(norm(card), sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()


def old_quantities(card, raw, stats):
    """Reconstruct the archived hashes while independently checking every new value.

    Only put aliases back into a *copy* after matching the complete normalized
    wire quantities to the original observation. The unchanged historical
    comparator then detects any other field-level drift.
    """
    from copy import deepcopy

    from product_adapter import semester

    source_units = {"lecture_source_units", "lab_source_units", "practice_source_units"}
    original = deepcopy(card)
    plan = original.get("plan")
    if plan is None:
        need(not raw, "Lost curriculum")
        return original
    seen = set()
    for element in plan["elements"]:
        locator = element["locator"]
        need(locator in raw and locator not in seen, "Content identity mismatch")
        seen.add(locator)
        observation = raw[locator]
        observations = observation["terms"] if element["kind"] == "item" else []
        for term, evidence in zip(element["terms"], observations, strict=True):
            stats["terms"] += 1
            old = semester(evidence, observation.get("hour_unit") or "unknown")
            need(term["semester"] == old["semester"], "Semester mismatch")
            quantities = sorted(
                old["quantities"], key=lambda q: (q["measure"], q["unit"])
            )
            expected = []
            for q in quantities:
                if q["value"] is not None:
                    q["value"] = float(q["value"])
                measure = q["measure"]
                if measure in ("з.е.", "Итого") or (
                    measure == "credits" and q["unit"] == "academic"
                ):
                    canonical = "hours" if measure == "Итого" else "credits"
                    unit = q["unit"] if canonical == "hours" else "ZET"
                    need(
                        dict(q, measure=canonical, unit=unit) in quantities,
                        "Unequal duplicate",
                    )
                    stats[
                        "credit_aliases" if canonical == "credits" else "hour_aliases"
                    ] += 1
                elif measure in source_units:
                    expected.append(dict(q, unit="source"))
                    stats["source_units"] += 1
                    stats["observed_source_units"] += int(q["value"] is not None)
                else:
                    expected.append(q)
            need(
                term["quantities"] == expected,
                "Unexpected semester quantities " + card["id"] + " " + locator,
            )
            term["quantities"] = quantities
    need(seen == raw.keys(), "Partial plan")
    return original


def compare(s, client, full):
    page = client.get("/api/v2/programs")
    page.raise_for_status()
    collection = page.json()
    reference = json.loads((HERE / "comparison.json").read_bytes())
    published = reference["verified_delivery"]["full" if full else "demo"]
    rows = {}
    archived = {}
    raw = {}
    stats = {
        "terms": 0,
        "credit_aliases": 0,
        "hour_aliases": 0,
        "source_units": 0,
        "observed_source_units": 0,
    }
    count = 0
    with s.connect() as control:
        control.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        current, manifest = control.execute("""
            SELECT r.id,r.manifest_sha256 FROM portal.head h JOIN portal.release r USING (revision)
        """).fetchone()
        legacy = control.execute(
            "SELECT release_key,source_bundle_sha256 FROM compat.publication"
        ).fetchone()
        expected = {
            key: record
            for key, *record in control.execute("""
            SELECT d.card_key,s.sha256,coalesce(d.locator,c.locator),rev.decision_id::text,
                   c.program_version_id::text,c.direction_version_id::text,
                   c.implementation_version_id::text,c.curriculum_release::text,
                   (SELECT count(*) FROM portal.exam e WHERE e.delivery_id=d.delivery_id AND e.card_key=d.card_key)
            FROM portal.current_card a JOIN portal.delta d USING(card_key,revision)
            JOIN portal.card c USING(card_key,delivery_id)
            JOIN portal.review rev USING(delivery_id)
            JOIN portal.source s ON s.id=c.source_id WHERE NOT d.withdrawn
        """)
        }
        if full:
            for card_id, locator, obs in control.execute("""
                SELECT d.card_key,e.locator,e.observation
                  FROM portal.current_card a JOIN portal.delta d USING(card_key,revision)
                  JOIN portal.card c USING(card_key,delivery_id)
                  JOIN cur.element e ON (c.organization_id,c.edition_id)=(e.organization_id,e.edition_id)
                 WHERE NOT d.withdrawn
            """):
                raw.setdefault(card_id, {})[locator] = obs
    v1 = client.get("/api/v1/programs?limit=1")
    v1.raise_for_status()
    need((v1.headers["x-release-id"], v1.headers["x-source-id"]) == legacy, "v1 trace")
    need(
        page.headers["x-release-id"] == str(current) == collection["release_id"],
        "v2 release",
    )
    need(
        page.headers["x-source-id"] == manifest == collection["manifest_sha256"],
        "v2 manifest",
    )
    for item in collection["items"]:
        key = item["id"]
        need(key not in rows, "duplicate API result")
        r = client.get("/api/v2/programs/" + key)
        r.raise_for_status()
        card = r.json()
        need(
            {k: v for k, v in card.items() if k != "plan"} == item,
            "card and list disagree",
        )
        need(
            r.headers["x-release-id"] == card["release_id"] == str(current),
            "card release",
        )
        need(r.headers["x-source-id"] == card["source"]["sha256"], "card header")
        exams = sum(len(a["exams"]) for a in card["admission"])
        need(
            [
                card["source"]["sha256"],
                card["source"]["locator"],
                card["review_decision_id"],
                card["program_version_id"],
                card["direction_version_id"],
                card["implementation_version_id"],
                card["curriculum_release"],
                exams,
            ]
            == expected[key],
            "database trace " + key,
        )
        content = {
            field: value
            for field, value in item.items()
            if field
            not in {
                "review_decision_id",
                "program_version_id",
                "direction_version_id",
                "implementation_version_id",
                "curriculum_release",
                "release_id",
                "editorial",
            }
            and not (field == "route" and value is None)
        }
        material = hashlib.sha256(
            json.dumps(content, sort_keys=True, ensure_ascii=False).encode()
        ).hexdigest()
        need(
            published[key] == material and item["editorial"] is None,
            "Delivery changed " + key,
        )
        count += exams
        rows[key] = digest(card)
        archived[key] = (
            digest(old_quantities(card, raw.get(key, {}), stats)) if full else rows[key]
        )
    need(rows.keys() == expected.keys(), "partial delivery")
    need(rows.keys() == published.keys(), "Incomplete reviewed inputs")
    baseline = reference["before"]
    matched = sorted(key for key in rows if baseline.get(key) == rows[key])
    changed = sorted(
        key for key in rows if key in baseline and baseline[key] != rows[key]
    )
    added = sorted(rows.keys() - baseline.keys())
    if full:
        need(baseline.keys() <= rows.keys(), "lost previously supplied card")
        normalized = sorted(key for key in rows if archived[key] != rows[key])
        need(
            all(key.startswith(("nn-", "tusur-", "rudn-")) for key in normalized),
            "Unexpected measure adjustment",
        )
        need(
            stats
            == {
                "terms": 2436,
                "credit_aliases": 1241,
                "hour_aliases": 800,
                "source_units": 666,
                "observed_source_units": 329,
            },
            "Changed semester coverage " + str(stats),
        )
        nonmetric = {k for k in rows if baseline.get(k) != archived[k]}
        need(
            nonmetric == reference["adjustments"].keys(),
            "unexplained semantic drift " + str(changed),
        )
    return {
        "release": str(current),
        "manifest": manifest,
        "v1_release": legacy[0],
        "v1_sha256": legacy[1],
        "traced": len(rows),
        "subjects": count,
        "matched": matched,
        "changed": changed,
        "added": added,
        "normalized": rows,
        "before_unit_correction": archived,
        "quantity_delta": stats,
        "metric_adjustments": sorted(key for key in rows if archived[key] != rows[key]),
    }

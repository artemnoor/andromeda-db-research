"""Cross-check the live seat endpoint against the restored academic snapshot."""

from andromeda_db2 import compat
from andromeda_db2.sandbox import need

PATH = "/api/v2/admissions/seats"
SHARED = "competition_pool:bmstu:2026:01.03.03:budget:separate"
ZERO = "competition_pool:bmstu:2026:offering:bmstu:2026:app8.1:p1:t1:r9:paid:general_competition"


def query(release, key):
    return {
        "query_kind": "pool_capacity",
        "target_ids": [key],
        "campaign_ref": "campaign:bmstu:2026",
        "as_of": "2026-10-03",
        "expected_release_key": release,
    }


def check_seats(target, client, release):
    target.verify()
    with compat.snapshot(target.dsn("reader")) as reader:
        need(reader.metadata["release_key"] == release, "Wrong restored release")
        digest = reader.metadata["source_bundle_sha256"]
        shared = reader.get("pools", SHARED)
        targets = shared["offering_keys"]
        need(len(set(targets)) > 1 and shared["places"] is None, "Missing shared pool")
        need(reader.get("pools", ZERO)["places"] == 0, "Missing observed zero")
    seen = set()
    kinds = set()

    def post(data, code=200):
        response = client.post(PATH, json=data)
        need(
            response.status_code == code,
            f"Seats expected {code}, got {response.status_code}",
        )
        if code != 200:
            return
        headers = response.headers
        answer = response.json()
        rid = headers.get("x-request-id")
        need(
            rid
            and rid not in seen
            and headers.get("x-db-mode") == "db2"
            and "no-store" in headers.get("cache-control", "")
            and release == headers["x-release-id"] == answer["release_key"]
            and digest == headers["x-source-id"] == answer["corpus_checksum"]
            and data["query_kind"] == answer["query_kind"]
            and data["target_ids"] == answer["query_targets"]
            and answer["rule_version"] == "seat-aggregation-v3"
            and answer["value"] is None
            and answer["included_allocations"] == []
            and answer["status"] == answer["aggregation_status"],
            "Unproven seat answer or inconsistent trace",
        )
        seen.add(rid)
        kinds.add(data["query_kind"])
        return answer

    base = query(release, SHARED)
    for key, quantity in ((ZERO, 0), (SHARED, None)):
        ans = post(query(release, key))
        need(
            ans["raw_pools"][0]["pool_capacity"] == quantity
            and ans["raw_pools"][0]["pool_key"] == key
            and ans["status"] == "indeterminate"
            and ans["uncertain_scope"]
            == [{"id": key, "reason": "valid_period_unknown"}]
            and ans["reasons"] == ["no_definite_applicable_allocation"]
            and ans["lower_bound"] is ans["upper_bound"] is None,
            "An absent date, unknown quantity or zero was reinterpreted",
        )
    for kind in (
        "accessible_competition_capacity",
        "aggregate_capacity",
        "dedicated_allocation",
        "sum_dedicated_allocations",
    ):
        ans = post(
            dict(
                base,
                query_kind=kind,
                target_ids=targets,
                funding_type_ref="budget",
                quota_type_ref="separate",
            )
        )
        need(
            [p["pool_key"] for p in ans["raw_pools"]] == [SHARED], "Double-counted pool"
        )
        if "dedicated" in kind:
            need(
                ans["status"] == "unknown"
                and ans["reasons"] == ["dedicated_distribution_not_stated"],
                "Inferred program-specific allocation",
            )
        else:
            need(ans["status"] == "indeterminate", "Unproven capacity")
    for field in base:
        post({k: v for k, v in base.items() if k != field}, 422)
    negatives = [
        ({"target_ids": [SHARED, ZERO]}, 422),
        ({"target_ids": [SHARED, SHARED]}, 422),
        ({"target_ids": [targets[0]]}, 404),
        ({"expected_release_key": "prior-publication"}, 409),
        ({"as_of": "2025-10-03"}, 422),
        ({"as_of": "2026-02-29"}, 422),
        ({"proof": {"complete": True}}, 422),
        ({"funding_type_ref": "paid"}, 422),
    ]
    for patch, code in negatives:
        post(dict(base, **patch), code)
    return {
        "source": digest,
        "release": release,
        "kinds": sorted(kinds),
        "answered": len(seen),
        "rejected": len(base) + len(negatives),
        "participants": len(set(targets)),
        "shared_pools": 1,
        "raw": [0, None],
        "verified_totals": 0,
    }


def check_withdrawn(client, release):
    code = client.post(PATH, json=query(release, ZERO)).status_code
    need(code == 503, "Withdrawn capacity was still served")
    return code

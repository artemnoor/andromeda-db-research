"""Real documents in synthetic receiving tenants, never mixed with CDE."""

from dataclasses import replace
from datetime import datetime

from andromeda_db2.curriculum import (
    PDF,
    XLSX,
    BinarySource,
    CurriculumClient,
    UnsupportedDocument,
)
from review import REGISTRY, plans, read


class Hold:
    version = "urfu-fixed-layout-audit-v1"

    def __init__(self, checks):
        self.checks = checks

    def parse(self, source):
        if source.sha256 != REGISTRY["urfu-new.pdf"]["sha256"]:
            raise ValueError("unexpected test input")
        if self.checks["negative_independent_hours"]:
            raise UnsupportedDocument("negative independent hours")
        raise AssertionError("anomalies lost")


def receive(db, root):
    from remediation_helpers import make_org

    def source(name, publisher, key, edition, media=PDF):
        item = REGISTRY[name]
        return BinarySource(
            source_key=key,
            edition=edition,
            publisher=publisher,
            origin=item["url"],
            observed_at=datetime.fromisoformat(item["observed_at"]),
            media_type=media,
            expected_sha256=item["sha256"],
            payload=read(root, name),
        )

    def deny(client, key, document, issue, adapter=None):
        answer = client.deliver(key, document, adapter)
        assert (
            answer["status"] == "quarantined"
            and answer["issue"] == issue
            and answer["document"] is None
        )
        assert client.deliver(key, document, adapter) == dict(answer, replayed=True)
        return issue

    observed = plans(root)
    urfu = make_org(db, "catalog")
    itmo = make_org(db, "outline")
    first = source("urfu.pdf", "УрФУ", "plan-9285", "1")
    second = source("urfu-new.pdf", "УрФУ", "plan-9285", "1")
    ai = source(
        "itmo.xlsx", "ИТМО", "ai360", "capture-" + REGISTRY["itmo.xlsx"]["sha256"], XLSX
    )
    issues = {}
    with db.connect("importer", autocommit=True) as conn:
        bio = CurriculumClient(conn, urfu["roles"]["importer"]["token"], urfu["org_id"])
        old = bio.deliver("old", first)
        assert old["status"] == "accepted" and old["editions"] == []
        issues["same_source_same_version_new_bytes"] = deny(
            bio, "collision", second, "document_version_conflict"
        )
        next_capture = replace(second, edition="1@2026-07-31")
        issues["missing_predecessor"] = deny(
            bio, "orphan", next_capture, "document_predecessor_mismatch"
        )
        linked = replace(next_capture, supersedes=old["document"])
        issues["workload_review"] = deny(
            bio,
            "attempt",
            linked,
            "unsupported_observations",
            Hold(observed["urfu-new.pdf"]),
        )
        new = bio.deliver("evidence-only", linked)
        assert (
            new["status"] == "accepted"
            and new["document"] != old["document"]
            and not new["editions"]
        )
        assert bio.deliver("old", first) == dict(old, replayed=True)
        cs = CurriculumClient(conn, itmo["roles"]["importer"]["token"], itmo["org_id"])
        wrong = replace(ai, expected_sha256=REGISTRY["itmo.xlsx"]["ev028_missing"])
        issues["archive_sha_not_interchangeable"] = deny(
            cs, "ev028", wrong, "hash_mismatch"
        )
        receipt = cs.deliver("later", ai)
        assert receipt["status"] == "accepted" and receipt["editions"] == []
    with db.admin() as a:
        subjects = [urfu["org_id"], itmo["org_id"]]
        assert a.execute(
            """select sha256,supersedes_id::text from cur.document where organization_id=%s order by at_revision""",
            (subjects[0],),
        ).fetchall() == [(first.sha256, None), (second.sha256, old["document"])]
        assert (
            a.execute(
                "select count(*) from cur.edition where organization_id in (%s,%s)",
                subjects,
            ).fetchone()[0]
            == 0
        )
        assert a.execute(
            "select revision,active_release from cur.head where organization_id in (%s,%s) order by revision",
            subjects,
        ).fetchall() == [(1, None), (2, None)]
    return {
        "issues": issues,
        "raw_documents": 3,
        "curriculum_editions": 0,
        "released": False,
    }

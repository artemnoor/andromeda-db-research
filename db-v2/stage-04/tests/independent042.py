"""Standalone acceptance probes for typed releases and time-bound HTTP reads."""

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import runpy
import threading
import time

import fitz
import psycopg

import http_delivery042 as delivery
import integrated042 as fixture
from cluster import isolated
from lab import deploy, rejected, success


def expected_refusal(conn, statement, params):
    try:
        with conn.transaction():
            conn.execute(statement, params)
    except psycopg.Error as error:
        return error.sqlstate
    return None


def independent_pdf_control(rows, oracle, official_path):
    source = rows["pool"][1]
    location = oracle["pool_document_locator"]
    raw = (official_path / "pools.pdf").read_bytes()
    with fitz.open(stream=raw, filetype="pdf") as handle:
        table = handle[location["page"] - 1].find_tables().tables[location["table"] - 1]
        cells = table.extract()[location["row"] - 1]
    assert sha256(raw).hexdigest() == source["source_sha256"]
    assert cells[1].startswith(source["direction_code"])
    assert int(cells[7]) == source["places"] == 2
    return int(cells[7])


def provenance_probe(sessions, rows, observed):
    subject = rows["pool"][1]["external_key"]
    fixture.activate(sessions, "official-slice", "independent-initial")
    assert fixture.read(sessions, "official-slice") == {"status": "not_ready"}
    fixture.project(sessions, "independent-initial")
    read = fixture.read(sessions, "official-slice")
    assert len(read["items"]) == 5
    with sessions.connect("reader") as conn:
        legit = success(conn, "SELECT a041.narrow_pool(%s,'official-slice',%s)",
                        (fixture.ORG, subject))[0]
        broad = success(conn, "SELECT a041.narrow_pool(%s,'official-slice','all-pools')",
                        (fixture.ORG,))[0]
        assert legit["status"] == "exact" and legit["value"] == observed
        assert broad["status"] == "indeterminate"

    adjusted = dict(rows["pool"][1], places=observed + 10)
    body = json.dumps(adjusted, ensure_ascii=False).encode("utf-8") + b"\n"
    with sessions.connect("importer") as conn:
        fixture.put(conn, "review-copy", "https://example.test/independent-record", body)
        assert fixture.extract(conn, "pool", "pool-independent", "review-copy", 1,
                               "official-pool", "bundle") == subject
        no_importer_review = expected_refusal(conn, "SELECT a041.attest_pool(%s,'pool-independent',%s,%s)",
                                              (fixture.ORG, observed + 10, "page 3 / table 1 / row 6"))
        assert no_importer_review == "42501"
    with sessions.connect("reviewer") as conn:
        attest = "SELECT a041.attest_pool(%s,%s,%s,%s)"
        bad_locator = expected_refusal(conn, attest,
            (fixture.ORG, "pool-real", observed, "page 1 / table 1 / row 1"))
        assert bad_locator == "23514"
        observed_mismatch = expected_refusal(conn, attest,
            (fixture.ORG, "pool-independent", observed, "page 3 / table 1 / row 6"))
        assert observed_mismatch == "23514"
        false_attestation = expected_refusal(conn, attest,
            (fixture.ORG, "pool-independent", observed + 10, "page 3 / table 1 / row 6"))
        checksum = success(conn, "SELECT a041.inspect_typed(%s,'pool-independent')", (fixture.ORG,))[0]["digest"]
        conn.execute("SELECT a041.review_typed(%s,'pool-independent',%s,'independent experimental check')",
                     (fixture.ORG, checksum))
    with sessions.connect("editor") as conn:
        assert rejected(conn, "UPDATE r042.pool SET quantity=7")["sqlstate"] == "42501"
        conn.execute("SELECT a041.accept_typed(%s,'pool-independent',%s)", (fixture.ORG, checksum))
        component = success(conn, "SELECT a041.stage_typed(%s,'pool-independent','{}')", (fixture.ORG,))[0]
        components = [f"typed/{kind}-real" for kind in fixture.FAMILIES if kind != "pool"] + [component]
        manifest = success(conn, "SELECT a041.prepare_release(%s,%s,'independent-copy',%s)",
                           (fixture.ORG, fixture.CHANNEL, components))[0]
    with sessions.connect("reviewer") as conn:
        conn.execute("SELECT a041.review_release(%s,%s,'independent-copy',%s)",
                     (fixture.ORG, fixture.CHANNEL, manifest))
    fixture.activate(sessions, "independent-copy", "independent-altered")
    fixture.project(sessions, "independent-altered")
    altered_catalog = next(item for item in fixture.read(sessions, "independent-copy")["items"] if item["kind"] == "pool")
    with sessions.connect("reader") as conn:
        result = success(conn, "SELECT a041.narrow_pool(%s,'independent-copy',%s)", (fixture.ORG, subject))[0]
    fixture.activate(sessions, "official-slice", "independent-restore")
    fixture.project(sessions, "independent-restore")
    assert fixture.read(sessions, "official-slice") == read
    return {"pdf_places": observed, "legitimate_narrow": legit["value"], "aggregate_status": broad["status"],
            "importer_attestation_sqlstate": no_importer_review, "wrong_locator_sqlstate": bad_locator,
            "mismatch_with_stored_value_sqlstate": observed_mismatch,
            "altered_payload_attestation_sqlstate": false_attestation,
            "altered_payload_status": result["status"], "altered_payload_value": result["value"],
            "catalog_quantity_status": altered_catalog.get("quantity_status"),
            "catalog_observation_quantity": altered_catalog["canonical"].get("quantity"),
            "catalog_observation_provenance": altered_catalog["provenance"], "rollback_matches": True}


def clock_probe(server, admin, token, resource):
    digest = sha256(token.encode()).hexdigest()
    if resource == "identity":
        statement = """UPDATE r042.http_identity SET expires_at=clock_timestamp()+interval '2 seconds'
                       WHERE token_digest=%s RETURNING expires_at"""
        params = (digest,)
    else:
        statement = """UPDATE r041.access SET validity=tstzrange(NULL,clock_timestamp()+interval '2 seconds')
                       WHERE (actor,organization,capability)=(%s,%s,'read') RETURNING upper(validity)"""
        params = (delivery.ACTOR, fixture.ORG)
    deadline = success(admin, statement, params)[0]
    admin.commit()
    observed = threading.Event()

    def before_send(_):
        remaining = (deadline - datetime.now(timezone.utc)).total_seconds()
        if remaining > 0:
            time.sleep(remaining + .05)
        observed.set()

    server.before_send = before_send
    try:
        status, _, body = delivery.get(server, token)
    finally:
        server.before_send = None
    assert observed.is_set()
    later, _, stale = delivery.get(server, token)
    assert later == 403 and stale == {"status": "denied"}
    if resource == "identity":
        admin.execute("UPDATE r042.http_identity SET expires_at=clock_timestamp()+interval '1 hour' WHERE token_digest=%s",
                      (digest,))
    else:
        admin.execute("UPDATE r041.access SET validity=tstzrange(NULL,NULL) WHERE (actor,organization,capability)=(%s,%s,'read')",
                      (delivery.ACTOR, fixture.ORG))
    admin.commit()
    return {"status_after_gate_expiry": status, "catalog_items_emitted": len((body or {}).get("items", [])),
            "next_request_status": later}


def stream_clock_probe(server, admin, token):
    digest = sha256(token.encode()).hexdigest()
    deadline = success(admin, """UPDATE r042.http_identity SET expires_at=clock_timestamp()+interval '2 seconds'
                                 WHERE token_digest=%s RETURNING expires_at""", (digest,))[0]
    admin.commit()
    release_stream = threading.Event()
    server.after_chunk = lambda: release_stream.wait(timeout=5)
    client, response = delivery.request(server, token, "/stream")
    try:
        assert response.status == 200 and json.loads(response.readline())["status"] == "item"
        remaining = (deadline - datetime.now(timezone.utc)).total_seconds()
        if remaining > 0:
            time.sleep(remaining + .05)
        release_stream.set()
        rows = [json.loads(row) for row in response]
        assert rows == [{"status": "denied"}], rows
    finally:
        release_stream.set()
        client.close()
        server.after_chunk = None
    return {"items_before_expiry": 1, "items_after_expiry": 0, "last_frame": rows[0]["status"]}


@contextmanager
def baseline_code(root):
    if root is None:
        yield
        return
    old_setup, old_server = fixture.setup, delivery.DeliveryServer

    def snapshot(conn):
        deploy(conn)
        for source in sorted((root / "runtime").glob("*.sql")):
            conn.execute(source.read_text(encoding="utf-8"))
        conn.commit()

    source = (root / "integrated042.py").read_text(encoding="utf-8")
    namespace = {"__file__": fixture.__file__, "__name__": "independent_baseline"}
    exec(compile(source, "integrated042-baseline.py", "exec"), namespace)
    namespace["deploy_runtime"] = snapshot
    fixture.setup = namespace["setup"]
    delivery.DeliveryServer = runpy.run_path(str(root / "validation/http042.py"))["DeliveryServer"]
    try:
        yield
    finally:
        fixture.setup, delivery.DeliveryServer = old_setup, old_server


def run(baseline, official_dir):
    with baseline_code(baseline), isolated() as cluster, cluster.connect() as admin:
        sessions, rows, oracle, _ = fixture.setup(cluster, admin)
        pdf = independent_pdf_control(rows, oracle, official_dir)
        result = {"postgres": success(admin, "SHOW server_version")[0],
                  "provenance": provenance_probe(sessions, rows, pdf)}
        token, unauthorized = delivery.row_token(admin, delivery.ACTOR), delivery.row_token(admin, "test041_editor")
        pool = delivery.pooled(cluster, admin)
        try:
            with delivery.serve(pool) as server:
                assert delivery.get(server, token)[0] == 200
                assert delivery.get(server, unauthorized)[0] == 403
                assert delivery.get(server, token, org="other-tenant")[0] == 403
                assert delivery.get(server, token, release="independent-copy")[0] == 409
                result["http"] = {"forbidden_principal_and_org": 403, "superseded_release": 409,
                                  "identity_expiry": clock_probe(server, admin, token, "identity"),
                                  "grant_expiry": clock_probe(server, admin, token, "grant"),
                                  "stream_identity_expiry": stream_clock_probe(server, admin, token)}
        finally:
            pool.close()
    return result


def main():
    import os

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline-runtime", type=Path)
    parser.add_argument("--output", type=Path, default=fixture.STAGE / "raw-results/independent042.json")
    args = parser.parse_args()
    evidence = run(args.baseline_runtime, Path(os.environ["ANDROMEDA_OFFICIAL_042"]))
    expected_status = 403 if args.baseline_runtime is None else 200
    expected_value = None if args.baseline_runtime is None else 12
    if args.baseline_runtime is None:
        assert evidence["provenance"]["catalog_quantity_status"] == "source_observation"
    matches = (
        evidence["provenance"]["altered_payload_value"] == expected_value
        and all(evidence["http"][key]["status_after_gate_expiry"] == expected_status
                for key in ("identity_expiry", "grant_expiry"))
    )
    if args.baseline_runtime is None:
        evidence = {"current": evidence}
        if args.output.exists():
            evidence.update({k: v for k, v in json.loads(args.output.read_text(encoding="utf-8")).items() if k != "current"})
    else:
        evidence = {"initial": evidence}
    record = json.dumps(evidence, ensure_ascii=False, indent=2) + "\n"
    args.output.write_text(record, encoding="utf-8", newline="\n")
    print(record)
    if not matches:
        raise SystemExit("Independent regression differed from the expected snapshot")


if __name__ == "__main__":
    main()

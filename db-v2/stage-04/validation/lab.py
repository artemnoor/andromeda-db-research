"""Deploy the experimental PostgreSQL model and probe key admission invariants."""
from copy import deepcopy
from datetime import datetime
import hashlib
import json
from pathlib import Path
import sys
import time

import psycopg
from cluster import isolated

HERE = Path(__file__).resolve().parents[1]
UPSTREAM = HERE.parent / "stage-03/prototypes/pg_smoke_schema.sql"
SCOPE = "ROW(%s,%s,%s::daterange,%s,%s,%s,%s,%s,%s,%s,%s,%s)::lab.admission_scope"


def deploy(conn):
    conn.execute(UPSTREAM.read_text(encoding="utf-8"))
    conn.execute((HERE / "experimental-schema/lab.sql").read_text(encoding="utf-8"))
    conn.commit()


def success(conn, statement, params=()):
    return conn.execute(statement, params).fetchone()


def rejected(conn, statement, params=()):
    try:
        with conn.transaction():
            conn.execute(statement, params)
    except psycopg.Error as error:
        return {"rejected": True, "sqlstate": error.sqlstate, "message": error.diag.message_primary}
    raise AssertionError("Expected DB rejection: " + statement)


def frame(parts):
    encoded = [str(v).encode() for v in parts]
    return hashlib.sha256(b"".join(str(len(v)).encode() + b":" + v for v in encoded)).hexdigest()


def proof_cases(conn):
    fixture = json.loads((HERE / "fixtures/seat-scope.json").read_text(encoding="utf-8"))
    scope = fixture["scope"]
    date = fixture["effective_on"]
    confirmed, expires, computed = (fixture[k] for k in ("confirmed", "expires", "computed"))
    members = fixture["members"]
    sha = hashlib.sha256(b"synthetic closed census").hexdigest()
    conn.execute(f"INSERT INTO lab.seat_snapshot (id,scope) VALUES ('S',{SCOPE})", scope)
    presealed = rejected(conn, f"INSERT INTO lab.seat_snapshot VALUES ('empty',{SCOPE},true,%s)",
                         (*scope, "0"*64))
    missing_census = rejected(conn, "UPDATE lab.seat_snapshot SET sealed=true WHERE id='S'")
    with conn.cursor() as cur:
        cur.executemany("INSERT INTO lab.seat_membership VALUES ('S',%s,%s)",
                        [(target, token) for target, seats in members.items() for token in seats])
        cur.executemany("INSERT INTO lab.seat_census VALUES ('S',%s,%s)",
                        [(target, len(seats)) for target, seats in members.items()])
    conn.execute("UPDATE lab.seat_snapshot SET sealed=true WHERE id='S'")
    member_digest = success(conn, "SELECT membership_digest FROM lab.seat_snapshot WHERE id='S'")[0]
    frames = [frame(["member", target, s]) for target, seats in members.items() for s in seats]
    frames += [frame(["census", target, len(seats)]) for target, seats in members.items()]
    assert member_digest == frame(["stage04-membership-1", *sorted(frames)])
    conn.execute(f"""INSERT INTO lab.seat_proof VALUES
                 ('proof','S',{SCOPE},%s,%s,'enumeration','review α',%s,%s)""",
                 (*scope, sha, member_digest, confirmed, expires))
    conn.execute(f"INSERT INTO lab.seat_query VALUES ('good',{SCOPE},'union_capacity',%s)", (*scope, date))
    digest_sql = success(conn, "SELECT lab.proof_digest(p) FROM lab.seat_proof p")[0]
    epoch = [f"{datetime.fromisoformat(v).timestamp():.6f}" for v in (confirmed, expires)]
    digest_py = frame(["stage04-proof-1", "proof", "S", sha, member_digest, "enumeration", "review α", *epoch,
                       scope[0], "2026-01-01", "2027-01-01", *scope[3:], *scope[1]])
    assert digest_py == digest_sql
    with conn.transaction():
        conn.execute("SET LOCAL DateStyle TO 'SQL, DMY'")
        conn.execute("SET LOCAL TimeZone TO 'America/Los_Angeles'")
        assert success(conn, "SELECT lab.proof_digest(p) FROM lab.seat_proof p")[0] == digest_py
    conn.execute("RESET DateStyle")
    conn.execute("RESET TimeZone")
    oracle = len(set().union(*members.values()))
    insert = "INSERT INTO lab.seat_result VALUES (%s,'proof',%s,%s,%s,%s)"
    v3 = "seat-aggregation-v3"
    cases = {
        "presealed": presealed,
        "missing_census": missing_census,
        "wrong_number": rejected(conn, insert, ("good", digest_py, computed, v3, oracle+1)),
        "wrong_digest": rejected(conn, insert, ("good", "0"*64, computed, v3, oracle)),
        "legacy_as_new": rejected(conn, insert, ("good", digest_py, computed, "seat-aggregation-v2", oracle)),
        "expired": rejected(conn, insert, ("good", digest_py, expires, v3, oracle)),
        "backdated_before_effective_date": rejected(conn, insert,
                                                    ("good", digest_py, confirmed, v3, oracle)),
        "late_membership": rejected(conn, "INSERT INTO lab.seat_membership VALUES ('S','P2','s5')"),
    }
    names = ("campaign", "targets", "effective_period", "organization", "stage", "education_level",
             "study_form", "funding", "quota", "entry_basis", "corpus_version", "allocation_version")
    mismatches = ("C2", ["P1"], "[2026-02-01,2027-01-01)", "ORG2", "extra", "master", "hybrid",
                  "paid", "special", "portfolio", "corpus-2", "allocations-2")
    for pos, (name, value) in enumerate(zip(names, mismatches, strict=True)):
        other = deepcopy(scope)
        other[pos] = value
        conn.execute(f"INSERT INTO lab.seat_query VALUES (%s,{SCOPE},'union_capacity',%s)",
                     (name, *other, date))
        cases[name] = rejected(conn, insert, (name, digest_py, computed, v3, oracle))
        assert cases[name]["message"] == "proof or snapshot scope mismatch"
    conn.execute(insert, ("good", digest_py, computed, v3, oracle))
    api = success(conn, "SELECT status, value, digest FROM lab.seat_api WHERE query='good'")
    assert api == ("exact", oracle, digest_py)
    conn.commit()
    return {"independent_set_oracle": oracle, "naive_sum": sum(map(len, members.values())),
            "api": api, "digest_matches_python": True, "digest_under_changed_session_format": True,
            "rejected": cases}


def main():
    start = time.perf_counter()
    with isolated() as cluster:
        with cluster.connect() as conn:
            deploy(conn)
            deployed = time.perf_counter() - start
            output = {"server_version": success(conn, "SHOW server_version")[0],
                      "deploy_wall_seconds_including_init": deployed,
                      "base_table_counts": conn.execute("""SELECT table_schema,count(*) FROM information_schema.tables
                        WHERE table_schema IN ('lab','proto') AND table_type='BASE TABLE' GROUP BY 1 ORDER BY 1""").fetchall(),
                      "seat_proof": proof_cases(conn)}
        with cluster.connect() as conn:
            assert success(conn, "SELECT count(*) FROM lab.seat_api") == (1,)
            conn.execute("INSERT INTO lab.proof_invalidation VALUES ('proof','fixture retracted')")
            conn.commit()
        with cluster.connect() as conn:
            assert success(conn, "SELECT count(*) FROM lab.seat_api") == (0,)
            assert success(conn, "SELECT count(*) FROM lab.seat_result") == (1,)
            output["seat_proof"]["revocation_committed_api_hidden_history_retained"] = True
    (HERE / "raw-results/lab.json").write_text(json.dumps(output, ensure_ascii=False, indent=2) + "\n",
                                              encoding="utf-8")
    print("PG", output["server_version"], "scope/digest/aggregate rejections:", len(output["seat_proof"]["rejected"]))


if __name__ == "__main__":
    main()

"""Laboratory transaction boundary around the pinned Product APIs."""
from hashlib import sha256
from time import perf_counter

from psycopg import sql
from psycopg.types.json import Jsonb
from andromeda_db2.extensions.client import accept_fields, put_revision, record_fields

from model import canonical, choice_rules, digest, evaluate, source_adapter, validate_edition


def scalar(conn, query, values=()):
    return conn.execute(query, values).fetchone()[0]


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def install(fixture, schema):
    from helpers import GROUP_FOR_ROLE, LOGIN_ROLES

    with fixture.admin() as conn:
        login = sql.Identifier(LOGIN_ROLES["importer"])
        conn.execute(sql.SQL("GRANT {}, {} TO {}").format(
            sql.Identifier(GROUP_FOR_ROLE["editor"]), sql.Identifier(GROUP_FOR_ROLE["reviewer"]), login))
        conn.execute("""
            CREATE SCHEMA curriculum_experiment;
            CREATE TABLE curriculum_experiment.receipt (
                org uuid, document text, revision text, fingerprint text NOT NULL,
                result jsonb NOT NULL, PRIMARY KEY (org, document, revision));
            CREATE TABLE curriculum_experiment.anchor (
                org uuid, kind text, handle text, entity uuid NOT NULL,
                PRIMARY KEY (org, kind, handle));
            CREATE TABLE curriculum_experiment.head (
                org uuid, edition text, document text NOT NULL, value jsonb NOT NULL,
                PRIMARY KEY (org, edition));
        """)
        conn.execute(sql.SQL("GRANT USAGE ON SCHEMA curriculum_experiment TO {}").format(login))
        conn.execute(sql.SQL("GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA curriculum_experiment TO {}").format(login))
        conn.execute("SET LOCAL ROLE andromeda_db2_owner")
        schema.install(conn)


def tokens_for(fixture, org):
    return {role: fixture.issue_token_for("importer", org["roles"][role]["actor_id"], [role], org["org_id"])
            for role in ("importer", "editor", "reviewer")}


def academic(conn, oid, tokens, program, cohort, obs, decision):
    from andromeda_db2.adapters.bmstu import _record_version_facts

    if cohort is None:
        return None

    def anchor(kind, handle, query, args, fields):
        prior = conn.execute("SELECT entity FROM curriculum_experiment.anchor WHERE org=%s AND kind=%s AND handle=%s",
                             (oid, kind, handle)).fetchone()
        if prior:
            return str(prior[0])
        key = f"curr-academic:{kind}:{handle}"
        result = scalar(conn, query, (tokens["editor"], oid, *args, obs, decision, key))
        _record_version_facts(editor_conn=conn, importer_conn=conn, editor_token=tokens["editor"],
            importer_token=tokens["importer"], org_id=oid, kind=kind, entity_id=str(result["entity_id"]),
            version_id=str(result["version_id"]), fields=fields, decision_id=str(decision),
            observation_id=str(obs), key=key)
        conn.execute("INSERT INTO curriculum_experiment.anchor VALUES (%s,%s,%s,%s)",
                     (oid, kind, handle, result["entity_id"]))
        return str(result["entity_id"])

    direction = anchor("direction", program["code"],
        """SELECT prg.create_direction(p_token => %s, p_organization_id => %s::uuid,
            p_level_code => 'bachelor', p_official_code => %s, p_name => %s,
            p_classifier_entry_id => NULL, p_qualification_label_observed => NULL,
            p_observation_id => %s::uuid, p_decision_id => %s::uuid, p_idempotency_key => %s)""",
        (program["code"], program["direction"]),
        {"official_code": program["code"], "name": program["direction"], "status": "active"})
    prog = anchor("program", program["id"],
        """SELECT prg.create_program(p_token => %s, p_organization_id => %s::uuid, p_direction_id => %s::uuid,
            p_name => %s, p_program_kind => 'main', p_status => 'active', p_first_admission_year => NULL,
            p_description => NULL, p_observation_id => %s::uuid, p_decision_id => %s::uuid, p_idempotency_key => %s)""",
        (direction, program["name"]), {"name": program["name"], "program_kind": "main", "status": "active"})
    return anchor("implementation", f"{program['id']}:{cohort}",
        """SELECT prg.create_implementation(p_token => %s, p_organization_id => %s::uuid, p_program_id => %s::uuid,
            p_admission_year => %s::int, p_profile_id => NULL, p_study_form => 'очная', p_study_form_status => 'known',
            p_language => NULL, p_language_status => 'unknown', p_duration_months => 48, p_duration_text => '4 года',
            p_campus_state => 'unknown', p_standard_id => NULL, p_standard_state => 'unknown',
            p_joint_agreement_id => NULL, p_status => 'active', p_observation_id => %s::uuid,
            p_decision_id => %s::uuid, p_idempotency_key => %s)""",
        (prog, cohort), {"study_form": "очная", "admission_year": cohort, "status": "active"})


def import_document(fixture, org, raw, doc, entries, programs, reviewed, *,
                    revision_key="v1", previous=None, before_commit=None):
    """Retry immutable input by key. A change requires explicit current predecessor IDs."""
    from sdk_lab import SCHEMA, observe, register

    started = perf_counter()
    if not revision_key or not entries:
        raise ValueError("revision key and editions are required")
    document = doc["id"]
    batch = {}
    for edition, rows in entries:
        validate_edition(edition)
        if edition["document"] != document or edition["source_sha256"] != doc["sha256"] or not rows:
            raise ValueError("edition must refer to the supplied source and have observations")
        key = f"{edition['plan']}:{edition['cohort']}"
        if key in batch:
            raise ValueError(f"duplicate edition {key}")
        batch[key] = (edition, rows, evaluate(edition, reviewed))
    if not batch:
        raise ValueError("at least one edition is required")
    from lab import source_file

    source_bytes = source_file(raw, doc).read_bytes()
    if sha256(source_bytes).hexdigest() != doc["sha256"]:
        raise ValueError(f"{document}: byte digest mismatch")
    fingerprint = digest({"document": doc, "programs": {edition["program"]: programs[edition["program"]]
                         for edition, _, _ in batch.values()}, "previous": previous, "batch": batch})
    oid = org["org_id"]
    tokens = org["curriculum_tokens"]
    imp, edit, reviewer = (tokens[k] for k in ("importer", "editor", "reviewer"))
    with fixture.connect("importer", autocommit=True) as conn, conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (f"curriculum:{oid}",))
        row = conn.execute("""SELECT fingerprint, result FROM curriculum_experiment.receipt
                              WHERE org=%s AND document=%s AND revision=%s""",
                           (oid, document, revision_key)).fetchone()
        if row:
            if row[0] != fingerprint:
                raise ValueError("revision key conflict")
            return dict(row[1], replayed=True, duration_ms=round((perf_counter()-started)*1000, 3))

        heads = {}
        for key in batch:
            head = conn.execute("SELECT document, value FROM curriculum_experiment.head WHERE org=%s AND edition=%s",
                                (oid, key)).fetchone()
            if head:
                if head[0] != document:
                    raise ValueError(f"edition anchor belongs to a different source: {key}")
                heads[key] = head[1]
        if {key: value["version_id"] for key, value in heads.items()} != (previous or {}):
            raise ValueError("explicit current predecessor required")
        if heads:
            edition_keys = {key for key, in conn.execute(
                "SELECT edition FROM curriculum_experiment.head WHERE org=%s AND document=%s", (oid, document))}
            if not edition_keys <= batch.keys():
                raise ValueError("source revision must carry every prior edition or an explicit retirement operation")

        artifact, doc_version = register(conn, imp, oid, doc, source_bytes)
        decision = scalar(conn, """SELECT gov.create_decision(%s,%s::uuid,'accept',ARRAY[%s]::text[],
            'Laboratory source transcription','{}'::text[],NULL,NULL,%s)""",
            (reviewer, oid, str(artifact), f"curr:{document}:{revision_key}:accept"))
        run = scalar(conn, "SELECT ing.begin_ingestion_run(%s,%s::uuid,%s,%s,%s)",
                     (imp, oid, f"curr:{digest([document, revision_key])}", revision_key, fingerprint))
        run_id = run["run_id"]
        conn.execute("SELECT ing.bind_run_artifacts(%s,%s::uuid,%s::uuid,%s::uuid[])", (imp, oid, run_id, [artifact]))
        revisions, prepared = {}, {}
        quarantined = 0

        def put(fields, obs, key):
            prior = heads.get(key, {})
            return put_revision(conn, edit, oid, SCHEMA.kind, fields, observation_id=obs,
                decision_id=decision, schema_version=SCHEMA.version, key=f"{document}:{revision_key}:{key}",
                entity_id=prior.get("entity_id"), supersedes_version_id=prior.get("version_id"),
                valid_from_open=True, valid_to_open=True, expected_spec=SCHEMA.spec())

        for key, (edition, rows, paths) in sorted(batch.items()):
            obs = observe(conn, imp, oid, artifact, doc_version, f"edition:{edition['cohort']}:{revision_key}",
                canonical({"rows": len(rows), "first": rows[0]["locator"], "last": rows[-1]["locator"]}),
                doc["retrieved_at"])
            impl = academic(conn, oid, tokens, programs[edition["program"]], edition["cohort"], obs, decision)
            fields = dict(plan_key=edition["plan"], status=edition["status"],
                          source_sha=edition["source_sha256"], payload=canonical(
                              {"edition": edition, "records": rows, "rules": choice_rules(rows, source_adapter(rows))}),
                          career_payload=canonical(paths))
            if impl:
                fields["implementation"] = impl
                fields["cohort"] = edition["cohort"]
            result = put(fields, obs, key)
            claims = record_fields(conn, imp, oid, result["version_id"], obs, fields)
            revisions[key] = result
            prepared[key] = (fields, obs, claims)
            for n, record in enumerate(rows, 1):
                category = record["category"]
                if category not in ("unparsed", "excluded_page") and (n != 1 or edition["status"] != "outline"):
                    continue
                problem = observe(conn, imp, oid, artifact, doc_version, record["locator"],
                    canonical({"category": category}), doc["retrieved_at"])
                scalar(conn, """SELECT ing.quarantine_row(%s,%s::uuid,%s::uuid,%s,%s,%s,%s,%s,%s::uuid)""",
                    (imp, oid, run_id, key, n, record["locator"],
                     "full_plan_unavailable" if edition["status"] == "outline" else "layout_needs_review",
                     Jsonb({"reason": record.get("reason", category)}), problem))
                quarantined += 1
        conn.execute("SELECT ing.attach_run(%s,%s::uuid,%s::uuid,'edit',NULL)", (edit, oid, run_id))
        for key, (fields, obs, claims) in prepared.items():
            result = revisions[key]
            require(put(fields, obs, key) == result, "revision changed while attaching run evidence")
            receipts = accept_fields(conn, edit, oid, result["version_id"], decision, claims)
            revisions[key] = dict(result, source_key=key, claims=claims, receipts=receipts)
            conn.execute("""INSERT INTO curriculum_experiment.head VALUES (%s,%s,%s,%s)
                ON CONFLICT (org, edition) DO UPDATE SET value=excluded.value""",
                (oid, key, document, Jsonb(result)))
        closed = scalar(conn, "SELECT ing.finish_ingestion_run(%s,%s::uuid,%s::uuid,'succeeded',%s)",
                        (edit, oid, run_id, Jsonb(dict(canonical_total=len(revisions), quarantine=quarantined))))
        result = dict(revisions=revisions, receipt=closed, quarantine=quarantined)
        conn.execute("INSERT INTO curriculum_experiment.receipt VALUES (%s,%s,%s,%s,%s)",
                     (oid, document, revision_key, fingerprint, Jsonb(result)))
        if before_commit is not None:
            before_commit()
    return dict(result, replayed=False, duration_ms=round((perf_counter()-started)*1000, 3))

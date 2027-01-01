"""One-off local DB2 typed extension acceptance using the installed SDK and Product test fixtures."""

import argparse
import hashlib
import json
import os
import sys
import tempfile
from dataclasses import replace
from datetime import date, datetime
from html.parser import HTMLParser
from pathlib import Path
from time import perf_counter
from uuid import UUID, uuid4

import andromeda_db2
import psycopg
import pytest
from andromeda_db2 import operations_publication as pub
from andromeda_db2.extensions import (
    Contract,
    ContractError,
    Item,
    Ref,
    Writer,
    install_order,
    value_at,
)
from andromeda_db2.extensions.registry import Registry

HERE = Path(__file__).resolve().parent
SERIES = Contract.load(HERE / "contracts/series.toml")
PRICE = Contract.load(HERE / "contracts/quote.toml")
DAY = date(2026, 12, 26)


class MuseumParagraphs(HTMLParser):
    """Match the named exhibit and its local paragraph coordinates, ignoring unrelated exhibits."""

    def __init__(self):
        super().__init__()
        self.element = None
        self.text = []
        self.selected = False
        self.paragraphs = []

    def handle_starttag(self, tag, attrs):
        if tag in {"p", "h2"}:
            self.element, self.text = tag, []

    def handle_data(self, data):
        if self.element:
            self.text.append(data)

    def handle_endtag(self, tag):
        if self.element == tag:
            text = " ".join("".join(self.text).split())
            if tag == "h2":
                self.selected = text == "Телевизор КВН-49"
            elif self.selected:
                self.paragraphs.append(text)
            self.element = None


def verify_extract(payload, data):
    if hashlib.sha256(payload).hexdigest() != data["original_sha256"]:
        raise ValueError("unapproved museum edition")
    parser = MuseumParagraphs()
    parser.feed(payload.decode("utf-8"))
    parser.close()
    model, price = data["series"], data["quote"]
    if (
        model["label"] != data["heading"]
        or len(parser.paragraphs) < 3
        or f"с {model['first_year']} до {model['last_year']} года"
        not in parser.paragraphs[0]
        or f"В {price['cited_year']} году аппарат стоил {price['amount']} руб."
        not in parser.paragraphs[2]
    ):
        raise ValueError("extract is inconsistent with museum evidence")


def provenance(importer, reviewer, oid, it, rt, data, payload, original):
    def one(sql, *args):
        return importer.execute(sql, args).fetchone()[0]

    mode = "original" if original else "extract"
    source = one(
        """select prv.register_source(%s,%s,%s,%s,%s,%s,'unknown',NULL)""",
        it,
        oid,
        f"museum-{oid}",
        "СПбПУ / музей / " + mode,
        "official_site" if original else "document_repository",
        "official_primary" if original else "official_secondary",
    )
    url = data["origin"] if original else "urn:andromeda:museum:extract"
    artifact = one(
        """select prv.ingest_artifact(%s,%s,%s,%s,%s,%s,%s,%s,'stored',%s)""",
        it,
        oid,
        source,
        url,
        url,
        data["retrieved_at"],
        "text/html" if original else "application/json",
        payload,
        mode,
    )
    edition = one(
        """select prv.register_document_edition(%s,%s,%s,'source',%s,%s,'museum',%s,NULL,NULL,%s,NULL)""",
        it,
        oid,
        artifact,
        source,
        data["heading"],
        "spb-mus",
        data["original_sha256"],
    )
    bindings = {}
    for key in ("series", "quote", "dated"):
        family = "quote" if key == "dated" else key
        facts = data[family].copy()
        if key == "quote":
            facts.pop("cited_year")
        obs = one(
            """select prv.record_observation(%s,%s,%s,%s,%s,%s,%s,%s,'import',%s,'ok','known','museum-v1')""",
            it,
            oid,
            artifact,
            edition,
            "anchor" if original else "json_pointer",
            data["coordinates"][family] if original else "/" + family,
            json.dumps(facts, ensure_ascii=False),
            key,
            data["retrieved_at"],
        )
        decision = reviewer.execute(
            """select gov.create_decision(%s,%s,'accept',ARRAY['museum']::text[],%s,'{}'::text[],NULL,NULL,%s)""",
            (
                rt,
                oid,
                f"Local test review {key} {data['origin']} {data['original_sha256']}",
                "museum-" + key,
            ),
        ).fetchone()[0]
        bindings[key] = (obs, decision)
    return bindings


def exercise(db, original):
    from remediation_helpers import make_org
    from test_m1_foundation import insert_grant

    data = json.loads((HERE / "extract.json").read_bytes())
    payload = (original or HERE / "extract.json").read_bytes()
    if original:
        verify_extract(payload, data)
        with pytest.raises(ValueError, match="inconsistent"):
            verify_extract(payload, dict(data, quote=dict(data["quote"], amount=900)))
        with pytest.raises(ValueError, match="unapproved"):
            verify_extract(payload + b" ", data)
    org = make_org(db, "museum")
    other = make_org(db, "other")
    oid = org["org_id"]
    roles = org["roles"]
    with db.admin() as admin:
        admin.execute("SET ROLE andromeda_db2_owner")
        for contract in install_order([PRICE, SERIES]):
            digest = contract.install(admin)
            assert admin.execute(contract.sql()).fetchone()[0] == digest
        admin.commit()
    with db.admin() as admin:
        service = db.create_actor(admin, "museum_scope_admin", "service")
        insert_grant(
            admin,
            actor_id=service,
            organization_id=oid,
            permission="administer",
            module_scope="unrestricted",
            release_scope="unrestricted",
        )
        grant = admin.execute(
            "select id from gov.permission_grant where actor_id=%s and permission_code='read'",
            (roles["reader"]["actor_id"],),
        ).fetchone()[0]
        admin.commit()

    def issue(actor, role):
        return db.issue_token_for(
            role, actor["roles"][role]["actor_id"], [role], actor["org_id"]
        )

    et, it, rt, read = (
        issue(org, role) for role in ("editor", "importer", "reviewer", "reader")
    )
    foreign = issue(other, "reader")
    with (
        db.connect("editor", autocommit=True) as e,
        db.connect("reviewer", autocommit=True) as r,
        db.connect("importer", autocommit=True) as i,
        db.connect("reader", autocommit=True) as rd,
    ):
        bindings = provenance(i, r, oid, it, rt, data, payload, original)
        reviewer = Registry(r, rt, UUID(str(oid)))
        dictionary = Registry(rd, read, UUID(str(oid)))
        terms = [
            {"code": "soviet_ruble", "label": "Советский рубль", "ordinal": 1},
            {"code": "russian_ruble", "label": "Российский рубль", "ordinal": 2},
        ]
        units = reviewer.publish(
            "museum_currency",
            "custom",
            "Единицы цены",
            "Разделять периоды",
            0,
            terms,
            "Раздельное хранение денежных единиц",
            uuid4(),
        )
        assert (
            dictionary.read("museum_currency")["vocabulary_id"]
            == units["vocabulary_id"]
        )
        price_command = (
            PRICE.kind,
            PRICE.version,
            0,
            "relation_type",
            "Цена, приведённая для указанной музейной серии",
            "approved",
            {"unit": UUID(units["vocabulary_id"])},
            "Утверждение структуры и справочника",
            uuid4(),
        )
        receipt = reviewer.review(*price_command)
        assert receipt == reviewer.review(*price_command)
        assert receipt["status"] == "approved"
        first_definition = dictionary.history(PRICE.kind)
        assert set(first_definition[0]["applies_to"]) == {"organization", SERIES.kind}
        assert first_definition[0]["vocabularies"] == {"unit": units["vocabulary_id"]}

        def item(schema, key, fields):
            return Item(
                schema, key, fields, *bindings[key], valid_from=DAY, valid_to_open=True
            )

        def publish(label):
            release = pub.publish_release(
                e,
                et,
                r,
                rt,
                oid,
                PRICE.channel,
                label,
                valid_on=DAY,
                policy_key=PRICE.kind,
                policy_version="1",
            )
            assert release["validation"]["status"] == "passed"
            assert (
                release["activation"]["manifest_digest"]
                == release["validation"]["manifest_digest"]
            )
            assert release["entry_counts"] == {
                "organization": 1,
                SERIES.kind: 1,
                PRICE.kind: 1,
            }
            return release["release_id"]

        writer = Writer(oid, e, et, i, it)
        model = item(SERIES, "series", dict(data["series"], custodian=oid))
        quote = item(
            PRICE,
            "quote",
            {
                "amount": data["quote"]["amount"],
                "unit": data["quote"]["unit"],
                "series": Ref("series"),
            },
        )
        with pytest.raises(ContractError):
            writer.write([quote])
        with pytest.raises(ContractError):
            writer.write([replace(model, fields=dict(model.fields, last_year=1948))])
        with pytest.raises(ContractError):
            writer.write([model, replace(quote, fields=dict(quote.fields, amount=-1))])

        def review_series(previous, status, reason):
            command = (
                SERIES.kind,
                SERIES.version,
                previous,
                "entity_type",
                "Серия музейной техники с указанным периодом выпуска",
                status,
                {},
                reason,
                uuid4(),
            )
            decision = reviewer.review(*command)
            assert decision == reviewer.review(*command)
            assert decision["event"] == previous + 1 and decision["status"] == status
            return decision

        assert dictionary.history(SERIES.kind) == []
        with pytest.raises(psycopg.Error, match="definition_not_approved"):
            writer.write([quote, model])
        with db.admin() as admin:
            assert admin.execute(
                "SELECT count(*) FROM ext.revision WHERE organization_id=%s AND kind IN (%s,%s)",
                (oid, SERIES.kind, PRICE.kind),
            ).fetchone() == (0,)
        assert dictionary.history(SERIES.kind) == []
        rejected = review_series(0, "rejected", "Не согласована область применения")
        first_event = dictionary.history(SERIES.kind)
        with pytest.raises(psycopg.Error, match="definition_not_approved"):
            writer.write([quote, model])
        with db.admin() as admin:
            assert admin.execute(
                "SELECT count(*) FROM ext.revision WHERE organization_id=%s AND kind IN (%s,%s)",
                (oid, SERIES.kind, PRICE.kind),
            ).fetchone() == (0,)
        approved = review_series(1, "approved", "Подтверждена связь с хранителем серии")
        approved_history = dictionary.history(SERIES.kind)
        assert approved_history[-1]["extension_kind"] == "entity_type"
        assert approved_history[-1]["applies_to"] == ["organization"]
        assert approved_history[-1]["vocabularies"] == {}
        receipts = writer.write([quote, model])
        assert writer.write([model, quote]) == receipts
        prior = receipts["quote"]
        old = publish("undated")
        frozen = pub.read_release(rd, read, old)["entries"]
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            pub.read_release(rd, foreign, old)
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            rd.execute("select * from ext.ext_museum_quote_v1")
        amendment = replace(
            item(
                PRICE,
                "dated",
                dict(data["quote"], series=receipts["series"]["entity_id"]),
            ),
            entity_id=prior["entity_id"],
            supersedes_version_id=prior["version_id"],
        )
        units_v2 = reviewer.publish(
            "museum_currency",
            "custom",
            "Единицы цены",
            "Уточнённая подпись",
            1,
            [dict(terms[0], label="Советский рубль (СССР)"), terms[1]],
            "Уточнение страны",
            uuid4(),
        )
        with pytest.raises(psycopg.Error, match="stale_or_unknown_vocabulary_code"):
            writer.write([amendment])
        assert (
            dictionary.read("museum_currency", version=1)["values"][0]["label"]
            == "Советский рубль"
        )
        new_command = (
            PRICE.kind,
            PRICE.version,
            1,
            "relation_type",
            price_command[4],
            "approved",
            {"unit": UUID(units_v2["vocabulary_id"])},
            "Проверка обновлённых подписей",
            uuid4(),
        )
        # A vocabulary update cannot redefine the relationship.
        with pytest.raises(psycopg.Error, match="invalid_definition_transition"):
            reviewer.review(
                *new_command[:4],
                "Стоимость всей коллекции",
                *new_command[5:-1],
                uuid4(),
            )
        updated = reviewer.review(*new_command)
        assert updated == reviewer.review(*new_command)
        assert dictionary.history(PRICE.kind, through_event=1) == first_definition
        timeline = dictionary.history(PRICE.kind)
        assert timeline == dictionary.history(PRICE.kind, through_event=2)
        for event, verdict in zip(timeline, (receipt, updated), strict=True):
            assert event["definition"] == price_command[4]
            assert event["event_no"] == verdict["event"]
            for field in ("status", "definition_id", "decision_id"):
                assert event[field] == verdict[field]
        assert timeline[1]["vocabularies"] == {"unit": units_v2["vocabulary_id"]}
        actual = writer.write([amendment])["dated"]
        assert writer.write([amendment])["dated"] == actual
        assert actual["version_id"] != prior["version_id"]
        with pytest.raises(psycopg.Error) as stale:
            writer.write([replace(amendment, key="stale")])
        assert stale.value.sqlstate in {"23514", "23P01"}, stale.value.sqlstate
        new = publish("dated")
        published = pub.read_release(rd, read, new)["entries"]
        archived = review_series(2, "archived", "Остановлен ввод новых музейных серий")
        with pytest.raises(psycopg.Error, match="definition_not_approved"):
            writer.write([replace(model, key="archived-series")])
        assert writer.write([model, quote]) == receipts
        assert dictionary.history(SERIES.kind, through_event=1) == first_event
        assert dictionary.history(SERIES.kind, through_event=2) == approved_history
        history = dictionary.history(SERIES.kind)
        assert history == dictionary.history(SERIES.kind, through_event=3)
        for event, decision in zip(
            history, (rejected, approved, archived), strict=True
        ):
            assert event["event_no"] == decision["event"]
            for key in ("status", "definition_id", "decision_id"):
                assert event[key] == decision[key]
        expected_bindings = (
            (receipts["series"], SERIES, approved),
            (prior, PRICE, receipt),
            (actual, PRICE, updated),
        )
        assert len({d["definition_id"] for _, _, d in expected_bindings}) == 3
        with db.admin() as admin:
            for row, schema, decision in expected_bindings:
                assert admin.execute(
                    """SELECT definition_id::text,organization_id::text,kind,schema_version
                       FROM ext.definition_binding WHERE version_id=%s""",
                    (row["version_id"],),
                ).fetchall() == [
                    (decision["definition_id"], str(oid), schema.kind, schema.version)
                ]
        assert pub.read_release(rd, read, new)["entries"] == published
        assert pub.read_active_release(rd, read, oid, PRICE.channel)["id"] == new != old
        assert pub.verify_release(rd, read, new)["valid"]
        assert pub.verify_release(rd, read, old)["snapshot_verified"]
        assert pub.read_release(rd, read, old)["entries"] == frozen
        for expected, year in [(prior, None), (actual, 1949)]:
            answer = value_at(
                rd,
                read,
                PRICE.kind,
                prior["entity_id"],
                valid_on=DAY,
                known_at=datetime.fromisoformat(expected["recorded_at"]),
            )
            assert answer["version_id"] == expected["version_id"]
            fields = answer["canonical_json"]["fields"]
            assert fields["amount"] == 1200 and fields.get("cited_year") == year
            assert fields["series"] == receipts["series"]["entity_id"]
        with db.connect("service", autocommit=True) as svc:
            token = db.issue_token_for("service", service, ["service"], oid)
            svc.execute(
                "select gov.revoke_grant(%s,%s,%s,'end of museum test')",
                (token, oid, grant),
            )
        for actor in [read, issue(org, "reader")]:
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                pub.read_active_release(rd, actor, oid, PRICE.channel)
            for release in [new, old]:
                with pytest.raises(psycopg.errors.InsufficientPrivilege):
                    pub.read_release(rd, actor, release)
    return {
        "sdk": andromeda_db2.__version__,
        "source": "html" if original else "extract",
        "artifact_sha256": hashlib.sha256(payload).hexdigest(),
        "types": [SERIES.kind, PRICE.kind],
        "releases": 2,
        "claims": len(prior["claims"])
        + len(actual["claims"])
        + len(receipts["series"]["claims"]),
        "quoted_year": [None, 1949],
        "vocabulary_editions": 2,
        "distinct_definition_bindings": len(expected_bindings),
        "series_definition_history": [event["status"] for event in history],
        "series_write_denied": ["unreviewed", "rejected", "archived"],
        "unapproved_vocabulary_change": "rejected",
        "meaning_change_without_new_schema": "rejected",
        "denials_after_revocation": 6,
        "snapshot_verified": True,
        "contracts": {
            x.name: hashlib.sha256(x.read_bytes()).hexdigest()
            for x in sorted((HERE / "contracts").glob("*.toml"))
        },
    }


def main():
    if not __debug__:
        raise RuntimeError("Enable assertions for the test")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--product", type=Path, required=True)
    parser.add_argument("--original", type=Path)
    parser.add_argument("--tmp", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if not os.environ.get("ANDROMEDA_DB2_PG_BIN"):
        raise ValueError("set ANDROMEDA_DB2_PG_BIN explicitly")
    sys.path.insert(0, str(args.product.resolve() / "backend/db_v2/tests"))
    from conftest import db as fixture
    from conftest import template_cluster
    from helpers import DisposableCluster

    args.tmp.mkdir(parents=True, exist_ok=True)
    start = perf_counter()
    with tempfile.TemporaryDirectory(
        dir=args.tmp.resolve(), prefix="spb-museum-"
    ) as home:
        cluster = DisposableCluster(Path(home))
        try:
            cluster.start()
            with psycopg.connect(cluster.admin_dsn()) as connection:
                host, port, dbroot = connection.execute(
                    "select inet_server_addr()::text,inet_server_port(),textsend(current_setting('data_directory'))"
                ).fetchone()
                try:
                    dbroot = dbroot.decode("utf-8")
                except UnicodeDecodeError:
                    if os.name != "nt":
                        raise
                    dbroot = dbroot.decode("mbcs")
                if (
                    host != "127.0.0.1/32"
                    or port != cluster.port
                    or Path(dbroot).resolve() != cluster.data.resolve()
                ):
                    raise RuntimeError("unexpected PostgreSQL target")
            template = template_cluster.__wrapped__(cluster)
            clone = fixture.__wrapped__(template)
            database = next(clone)
            try:
                result = exercise(database, args.original)
                result["postgresql"] = cluster.server_version_num
            finally:
                clone.close()
        finally:
            cluster.stop()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        json.dumps(result, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    print("PASS", result["source"], round(perf_counter() - start, 3), "seconds")


if __name__ == "__main__":
    main()

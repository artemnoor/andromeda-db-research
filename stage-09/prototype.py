"""PostgreSQL prototypes with a common command and read interface."""
from collections import defaultdict, deque
from contextlib import contextmanager
from datetime import date
import hashlib
import json
from pathlib import Path
import re

from psycopg import sql
from psycopg.types.json import Jsonb
from psycopg.types.range import DateRange

SCHEMA = Path(__file__).with_name("schema.sql")
TOTAL_DATE = date(2026, 7, 1)


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str).encode()


def digest(value):
    return hashlib.sha256(value).hexdigest()


class Rejected(ValueError):
    pass


def bfs(edges, origin):
    adjacent = defaultdict(list)
    for left, right in edges:
        adjacent[left].append(right)
    paths = {origin: [origin]}
    queue = deque([origin])
    while queue:
        left = queue.popleft()
        for right in sorted(adjacent[left]):
            if right not in paths:
                paths[right] = paths[left] + [right]
                queue.append(right)
    del paths[origin]
    return paths


def validate_graph(nodes, edges):
    ids = {node[0] for node in nodes}
    if len(ids) != len(nodes):
        raise Rejected("duplicate node")
    hierarchy = defaultdict(list)
    incoming = dict.fromkeys(ids, 0)
    for origin, target, relation in edges:
        if origin not in ids or target not in ids or origin == target or relation not in {"hierarchy", "cooperation"}:
            raise Rejected("invalid edge")
        if relation == "hierarchy":
            hierarchy[origin].append(target)
            incoming[target] += 1
    queue = deque(node for node, degree in incoming.items() if not degree)
    visited = 0
    while queue:
        node = queue.popleft()
        visited += 1
        for child in hierarchy[node]:
            incoming[child] -= 1
            if not incoming[child]:
                queue.append(child)
    if visited != len(ids):
        raise Rejected("cycle in hierarchy")


class Prototype:
    def __init__(self, connection, schema, incremental=False, *, initialize=False):
        if not re.fullmatch(r"[a-z][a-z0-9_]*", schema):
            raise ValueError("invalid schema")
        self.db = connection
        self.schema = schema
        self.incremental = incremental
        self.db.autocommit = True
        if initialize:
            with self.db.transaction():
                self.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
                self.set_schema()
                self.execute(SCHEMA.read_text(encoding="utf-8"))
                self.execute(sql.SQL("GRANT USAGE ON SCHEMA {} TO stage9_reader").format(sql.Identifier(schema)))
                self.execute("GRANT SELECT ON rights, facts, nodes, edges, summaries TO stage9_reader")

    def execute(self, query, args=None):
        return self.db.execute(query, args)

    def set_schema(self):
        self.execute(sql.SQL("SET LOCAL search_path TO {}, pg_catalog").format(sql.Identifier(self.schema)))

    @contextmanager
    def transaction(self, *, consistent=False):
        with self.db.transaction():
            if consistent:
                self.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
            self.set_schema()
            yield

    @contextmanager
    def as_reader(self, actor):
        self.execute("SELECT set_config('andromeda.actor', %s, true)", (actor,))
        # A savepoint restores role and state if a read fails.
        with self.db.transaction():
            self.execute("SET LOCAL ROLE stage9_reader")
            yield
            self.execute("RESET ROLE")

    def allow(self, actor, scope, enabled):
        if not actor or not scope:
            raise Rejected("public scope cannot be granted or revoked")
        with self.transaction():
            self.execute("SELECT 1 FROM control FOR UPDATE")
            if enabled:
                changed = self.execute("INSERT INTO rights VALUES (%s,%s) ON CONFLICT DO NOTHING", (actor, scope))
            else:
                changed = self.execute("DELETE FROM rights WHERE actor=%s AND scope=%s", (actor, scope))
            if changed.rowcount:
                self.execute("UPDATE control SET rights_epoch=rights_epoch+1")

    def _pointer(self):
        return self.execute("SELECT published,rights_epoch FROM control").fetchone()

    def submit(self, command, parent, registered, available, changes, nodes, edges, review=()):
        request_sha = digest(canonical([parent, registered, available, changes, nodes, edges, review]))
        with self.transaction():
            self.execute("SELECT 1 FROM control FOR UPDATE")
            old = self.execute("SELECT id,request_sha FROM editions WHERE command_id=%s", (command,)).fetchone()
            if old:
                if old[1] != request_sha:
                    raise Rejected("command id already used with other data")
                return old[0]
            latest = self.execute("SELECT id,registered,available FROM editions ORDER BY id DESC LIMIT 1").fetchone()
            if parent != (latest[0] if latest else None):
                raise Rejected("stale parent")
            if available < registered or (latest and (registered < latest[1] or available < latest[2])):
                raise Rejected("release dates must be monotonic")
            validate_graph(nodes, edges)
            era = self.execute(
                """INSERT INTO editions(parent,command_id,request_sha,registered,available,manifest_sha,rules_version)
                   VALUES (%s,%s,%s,%s,%s,'',1) RETURNING id""", (parent, command, request_sha, registered, available),
            ).fetchone()[0]
            revisions = dict(self.execute("SELECT university,revision FROM editions_universities WHERE edition=%s", (parent,)))
            for university, entries in changes.items():
                revisions[university] = era
                seen = defaultdict(list)
                for entry in entries:
                    low, high = map(date.fromisoformat, entry["valid"])
                    if low >= high or any(low < stop and start < high for start, stop in seen[entry["key"]]):
                        raise Rejected("invalid or overlapping validity period")
                    if not entry["publisher"] or not entry["document_no"] or not entry["locator"]:
                        raise Rejected("missing provenance")
                    if entry["key"] == "seats" and (type(entry["value"]) is not int or entry["value"] < 0):
                        raise Rejected("seats must be a nonnegative integer")
                    seen[entry["key"]].append((low, high))
                    payload = entry["document"].encode()
                    checksum = digest(payload)
                    self.execute("INSERT INTO documents VALUES (%s,%s) ON CONFLICT DO NOTHING", (checksum, payload))
                    self.execute(
                        "INSERT INTO facts VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                        (era, university, entry["key"], DateRange(low, high), Jsonb(entry["value"]),
                         entry["title"], entry["locator"], checksum, entry["publisher"], entry["document_no"], entry["scope"]),
                    )
            with self.db.cursor() as cursor:
                cursor.executemany("INSERT INTO editions_universities VALUES (%s,%s,%s)",
                                   [(era, university, revision) for university, revision in revisions.items()])
                cursor.executemany("INSERT INTO nodes VALUES (%s,%s,%s)", [(era, *node) for node in nodes])
                cursor.executemany("INSERT INTO edges VALUES (%s,%s,%s,%s)", [(era, *edge) for edge in edges])
            self.execute("""INSERT INTO editions_documents
                SELECT DISTINCT m.edition,f.source_sha FROM editions_universities m JOIN facts f
                ON (f.revision,f.university)=(m.revision,m.university) WHERE m.edition=%s""", (era,))
            for ordinal, item in enumerate(review):
                payload = item["document"].encode()
                checksum = digest(payload)
                self.execute("INSERT INTO documents VALUES (%s,%s) ON CONFLICT DO NOTHING", (checksum, payload))
                self.execute("INSERT INTO editions_documents VALUES (%s,%s) ON CONFLICT DO NOTHING", (era, checksum))
                self.execute("INSERT INTO intake_review VALUES (%s,%s,%s,%s)",
                             (era, ordinal, checksum, Jsonb({k: v for k, v in item.items() if k != "document"})))
            content = self._manifest_data(era)
            self.execute("UPDATE editions SET manifest_sha=%s WHERE id=%s", (digest(canonical(content)), era))
            self.execute("INSERT INTO outbox(edition) VALUES (%s)", (era,))
            return era

    def _manifest_data(self, edition):
        header = self.execute("SELECT parent,registered,available,rules_version FROM editions WHERE id=%s", (edition,)).fetchone()
        members = self.execute("SELECT university,revision FROM editions_universities WHERE edition=%s ORDER BY 1", (edition,)).fetchall()
        docs = self.execute("SELECT sha FROM editions_documents WHERE edition=%s ORDER BY 1", (edition,)).fetchall()
        facts = self.execute("""SELECT f.university,f.key,f.valid::text,f.value,f.title,f.evidence,f.source_sha,
                   f.publisher,f.document_no,f.scope
            FROM editions_universities m JOIN facts f ON (f.revision,f.university)=(m.revision,m.university)
            WHERE m.edition=%s ORDER BY f.university,f.key,f.valid""", (edition,)).fetchall()
        nodes = self.execute("SELECT id,scope FROM nodes WHERE edition=%s ORDER BY 1", (edition,)).fetchall()
        edges = self.execute("SELECT origin,destination,relation FROM edges WHERE edition=%s ORDER BY 1,2,3", (edition,)).fetchall()
        review = self.execute("SELECT source_sha,payload FROM intake_review WHERE edition=%s ORDER BY ordinal",
                              (edition,)).fetchall()
        return [header, members, docs, facts, nodes, edges, review]

    def review(self, edition):
        with self.transaction(consistent=True):
            return self.execute("SELECT source_sha,payload FROM intake_review WHERE edition=%s ORDER BY ordinal",
                                (edition,)).fetchall()

    def _apply(self, edition, today, fail=False):
        self.execute("SELECT 1 FROM control FOR UPDATE")
        previous, available, completed = self.execute("""SELECT parent,available,completed
            FROM editions JOIN outbox ON outbox.edition=editions.id WHERE id=%s""", (edition,)).fetchone()
        if completed:
            return False
        parent_day = self.execute("SELECT published_on FROM outbox WHERE edition=%s", (previous,)).fetchone()
        if available > today or (parent_day and parent_day[0] and parent_day[0] > today) or self._pointer()[0] != previous:
            return False
        self._verify(edition)
        if self.incremental:
            self.execute("""INSERT INTO summaries
                SELECT %s,s.university,s.scope,s.total FROM summaries s JOIN editions_universities m
                ON m.university=s.university WHERE s.edition=%s AND m.edition=%s AND m.revision<>%s""",
                (edition, previous, edition, edition))
            self.execute("""INSERT INTO summaries
                SELECT %s,university,scope,sum(value::bigint) FROM facts
                WHERE revision=%s AND key='seats' AND valid @> %s GROUP BY university,scope""",
                (edition, edition, TOTAL_DATE))
        if fail:
            raise RuntimeError("interrupted before pointer switch")
        self.execute("UPDATE control SET published=%s", (edition,))
        self.execute("UPDATE outbox SET completed=true,published_on=%s WHERE edition=%s", (today, edition))
        return True

    def apply(self, edition, today, *, fail=False):
        with self.transaction():
            return self._apply(edition, today, fail)

    def _verify(self, edition):
        expected = self.execute("SELECT manifest_sha FROM editions WHERE id=%s", (edition,)).fetchone()[0]
        if digest(canonical(self._manifest_data(edition))) != expected:
            raise Rejected("manifest mismatch")
        if self.execute("""SELECT 1 FROM editions_documents m LEFT JOIN documents d USING (sha)
                           WHERE m.edition=%s AND (d.sha IS NULL OR d.sha<>encode(sha256(d.content),'hex'))""",
                        (edition,)).fetchone():
            raise Rejected("missing or corrupted document")
        return expected

    def verify_current(self):
        with self.transaction(consistent=True):
            current, _ = self._pointer()
            return self._verify(current)

    def facts(self, actor, event_day, *, knowledge_day=None, mode="published", university=None):
        if mode not in {"registered", "published"}:
            raise ValueError("unknown history mode")
        with self.transaction(consistent=True):
            current, epoch = self._pointer()
            if knowledge_day is None:
                if mode != "published":
                    raise ValueError("registered history requires a cutoff")
                edition = current
            else:
                if mode == "registered":
                    edition = self.execute("SELECT max(id) FROM editions WHERE registered<=%s",
                                           (knowledge_day,)).fetchone()[0]
                else:
                    edition = self.execute("SELECT max(edition) FROM outbox WHERE published_on<=%s AND edition<=%s",
                                           (knowledge_day, current)).fetchone()[0]
            if mode == "registered" and actor != "editor":
                raise Rejected("registered history requires editorial access")
            members = list(self.execute("""SELECT university,revision FROM editions_universities
                WHERE edition=%s AND (%s::text IS NULL OR university=%s) ORDER BY 1""", (edition, university, university)))
            schools, revisions = zip(*members) if members else ((), ())
            with self.as_reader(actor):
                rows = self.execute("""SELECT f.university,key,value,title,evidence,source_sha,publisher,document_no
                    FROM unnest(%s::text[],%s::int[]) AS m(university,revision)
                    JOIN facts f USING (university,revision) WHERE valid @> %s ORDER BY f.university,key""",
                    (list(schools), list(revisions), event_day))
                output = [dict(zip(("university", "key", "value", "title", "locator", "sha", "publisher", "document_no"),
                                   row)) for row in rows]
            return {"edition": edition, "epoch": epoch, "facts": output}

    def total(self, actor):
        with self.transaction(consistent=True):
            edition, _ = self._pointer()
            if self.incremental:
                with self.as_reader(actor):
                    return self.execute("SELECT coalesce(sum(total),0)::bigint FROM summaries WHERE edition=%s",
                                        (edition,)).fetchone()[0]
            members = list(self.execute("SELECT university,revision FROM editions_universities WHERE edition=%s", (edition,)))
            schools, revisions = zip(*members) if members else ((), ())
            with self.as_reader(actor):
                return self.execute("""SELECT coalesce(sum(value::bigint),0)::bigint
                    FROM unnest(%s::text[],%s::int[]) AS m(university,revision)
                    JOIN facts USING (university,revision) WHERE key='seats' AND valid @> %s""",
                    (list(schools), list(revisions), TOTAL_DATE)).fetchone()[0]

    def paths(self, actor, origin, *, prepare=False):
        with self.transaction(consistent=True):
            edition, epoch = self._pointer()
            identity = (edition, epoch, actor, origin)
            if self.incremental:
                cached = self.execute("SELECT paths FROM reachability WHERE (edition,epoch,actor,origin)=(%s,%s,%s,%s)",
                                      identity).fetchone()
                if cached:
                    return cached[0]
            with self.as_reader(actor):
                visible = self.execute("SELECT 1 FROM nodes WHERE edition=%s AND id=%s", (edition, origin)).fetchone()
                links = self.execute("SELECT DISTINCT origin,destination FROM edges WHERE edition=%s", (edition,)).fetchall()
                result = bfs(links, origin) if visible else {}
            if self.incremental and prepare and edition is not None:
                self.execute("INSERT INTO reachability VALUES (%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING", (*identity, Jsonb(result)))
            return result

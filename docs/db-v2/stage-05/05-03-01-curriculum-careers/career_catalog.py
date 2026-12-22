"""Persist the reviewed catalog used for live career publication in the local lab."""
from contextlib import closing, contextmanager
import json
from pathlib import Path
import sqlite3

from career_evidence import ReviewedEvidence, revision_number
from model import canonical, digest


class CatalogConflict(ValueError):
    """The writer prepared an update from a superseded revision."""


class EvidenceCatalog:
    """One trusted local catalog with immutable revisions and serialized updates."""

    def __init__(self, path: Path, raw):
        self._path = path
        self._raw = raw

    @contextmanager
    def _transaction(self):
        with closing(sqlite3.connect(self._path, isolation_level=None)) as connection:
            connection.execute("BEGIN IMMEDIATE")
            try:
                yield connection
            except BaseException:
                connection.rollback()
                raise
            else:
                connection.commit()

    @staticmethod
    def _latest(connection):
        return connection.execute(
            "SELECT revision, fingerprint, inputs FROM career_catalog ORDER BY revision DESC LIMIT 1"
        ).fetchone()

    @staticmethod
    def _decode(row):
        data = json.loads(row[2])
        if digest(data) != row[1]:
            raise ValueError("stored catalog fingerprint disagrees with inputs")
        return data

    def commit(self, inputs, *, expected_revision):
        """Install checked inputs against an explicit predecessor. Editorial events are append-only."""
        revision_number(expected_revision, initial=True)
        candidate = ReviewedEvidence(**inputs, raw=self._raw).inputs
        fingerprint = digest(candidate)
        with self._transaction() as connection:
            connection.execute("""CREATE TABLE IF NOT EXISTS career_catalog (
                revision INTEGER PRIMARY KEY,
                fingerprint TEXT NOT NULL,
                inputs TEXT NOT NULL
            )""")
            latest = self._latest(connection)
            previous = latest[0] if latest else 0
            if previous != expected_revision:
                raise CatalogConflict(f"expected revision {expected_revision}, current revision {previous}")
            if latest:
                data = self._decode(latest)
                events = data["decisions"]
                if canonical(candidate["decisions"][:len(events)]) != canonical(events):
                    raise ValueError("catalog update changed prior editorial events")
                if latest[1] == fingerprint:
                    return previous
            revision = revision_number(previous + 1)
            connection.execute("INSERT INTO career_catalog VALUES (?, ?, ?)",
                               (revision, fingerprint, canonical(candidate)))
            return revision

    @contextmanager
    def current(self):
        """Pin the committed revision through a read or a Product activation."""
        if not self._path.is_file():
            raise ValueError("no committed career catalog")
        with self._transaction() as connection:
            row = self._latest(connection)
            if row is None:
                raise ValueError("no committed career catalog")
            yield row[0], ReviewedEvidence(**self._decode(row), raw=self._raw)

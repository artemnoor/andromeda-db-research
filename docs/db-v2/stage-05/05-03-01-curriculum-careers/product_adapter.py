"""Registered curriculum formats for the installed DB 2.0 SDK."""
from datetime import datetime
from pathlib import Path
import tempfile
from zipfile import BadZipFile

import fitz
from openpyxl.utils.exceptions import InvalidFileException

from andromeda_db2.curriculum import BinarySource, PDF, UnsupportedDocument, XLSX

from adapters import extract
from model import choice_rules, editions, quantity, source_adapter


MEDIA_TYPES = {"pdf": PDF, "xlsx": XLSX, "html": "text/html"}


def capture(path, record):
    scope = {}
    if record.get("program") and record.get("cohort") is not None:
        scope = {"scope_plan": f"{record['program']}:plan", "scope_cohort": int(record["cohort"])}
    return BinarySource.from_file(
        path, source_key=record["id"], edition=record["edition"], publisher=record["publisher"],
        origin=record["url"], observed_at=datetime.fromisoformat(record["retrieved_at"]),
        media_type=MEDIA_TYPES[record["ext"]], expected_sha256=record["sha256"], **scope,
    )


def semester(term, unit):
    measures = term["quantities"]
    quantities = []
    for measure, measure_unit in (("credits", "ZET"), ("hours", unit)):
        state, value = quantity(measures, measure)
        quantities.append(dict(measure=measure, unit=measure_unit, state=state, value=value))
    details = measures.get("detail", {})
    for label, value in details.items():
        quantities.append(dict(measure=label, unit="ZET" if label == "з.е." else unit,
                               state="known" if value is not None else "unknown", value=value))
    return dict(semester=term["semester"], control_state=term["control_status"],
                controls=[dict(kind=c["label"], locator=c.get("cell", c.get("locator"))) for c in term["controls"]],
                quantities=quantities)


def normalize(edition, observations, academic):
    rules = choice_rules(observations, source_adapter(observations))
    options = {loc for rule in rules.values() for loc in rule["options"]}
    parents = {child: option for rule in rules.values() for option, children in rule["membership"].items()
               for child in children if child != option}
    elements = []
    for row in observations:
        if row["category"] not in {"item", "option_bundle"}:
            continue
        locator = row["locator"]
        group = row.get("choice")
        parent = row.get("bundle_parent", parents.get(locator))
        elements.append(dict(
            locator=locator, block=row["block"], code=row.get("code"), title=row["title"],
            kind="bundle" if row["category"] == "option_bundle" else "item",
            scope="choice" if group is not None else row["scope"], choice=group, parent=parent,
            selectable=locator in options, observation=row,
            terms=[semester(term, row.get("hour_unit") or "unknown") for term in row["terms"]]
            if row["category"] == "item" else [],
        ))
    return dict(plan=edition["plan"], cohort=edition["cohort"], implementation_version=str(academic),
                coverage=edition["status"],
                groups=[dict(key=key, locator=rule["evidence"], minimum=rule["minimum"], maximum=rule["maximum"])
                        for key, rule in rules.items()], elements=elements)


class RegisteredPlanAdapter:
    """Bind a known publisher format and Academic versions before reading captured bytes."""

    def __init__(self, record, program, academic_versions, *, observations=None):
        self.record = record.copy()
        self.program = program.copy()
        self.academic_versions = dict(academic_versions)
        self.version = f"{record['adapter']}:research-observations-v1"
        self._registered_observations = observations

    def parse(self, source):
        if (source.source_key != self.record["id"] or source.sha256 != self.record["sha256"]
                or self.record["adapter"] == "itmo_grid"):
            raise UnsupportedDocument("source outside supported complete curriculum format")
        observations = self._registered_observations
        if observations is None:
            with tempfile.TemporaryDirectory(prefix="db2-curriculum-parser-") as directory:
                source_path = Path(directory) / f"payload.{self.record['ext']}"
                source_path.write_bytes(source.payload)
                try:
                    observations = extract(source_path, self.record)
                except (BadZipFile, InvalidFileException, fitz.FileDataError, KeyError, ValueError) as error:
                    raise UnsupportedDocument("unrecognized registered format") from error
        result = []
        for edition, rows in editions(self.program, self.record, observations):
            if edition["cohort"] not in self.academic_versions:
                raise UnsupportedDocument("no matching Academic implementation version")
            result.append(normalize(edition, rows, self.academic_versions[edition["cohort"]]))
        return result

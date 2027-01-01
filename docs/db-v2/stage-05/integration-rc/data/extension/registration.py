"""Verify the reviewer decision, its read-side history and each typed receipt."""

from uuid import UUID, uuid5

from andromeda_db2.extensions.registry import Registry
from andromeda_db2.sandbox import need


def approve_first(contract, digest, owner, reviewer, reader, shape, meaning):
    """Use a separate decision and command per organization and schema."""
    org = UUID(str(owner))
    review = Registry(*reviewer, org)
    history = Registry(*reader, org)
    need(history.history(contract.kind) == [], "Unexpected earlier registration")
    command = (
        contract.kind,
        contract.version,
        0,
        shape,
        meaning,
        "approved",
        {},
        "Test registration for the scoped observation and its typed dependencies",
        uuid5(org, "definition:" + digest),
    )
    receipt = review.review(*command)
    need(receipt == review.review(*command), "Changed registration on retry")
    events = history.history(contract.kind)
    need(
        len(events) == 1 and events == history.history(contract.kind, through_event=1),
        "Ambiguous registration history",
    )
    event = events[0]
    targets = {"organization"} | {
        rule["target"]
        for rule in contract.spec()["fields"].values()
        if rule["type"] in ("reference", "references")
    }
    need(
        event["event_no"] == receipt["event"] == 1
        and event["organization_id"] == str(org)
        and event["kind"] == contract.kind
        and event["schema_version"] == contract.version
        and event["schema_digest"] == digest
        and event["status"] == receipt["status"] == "approved"
        and event["definition_id"] == receipt["definition_id"]
        and event["decision_id"] == receipt["decision_id"]
        and event["extension_kind"] == shape
        and event["definition"] == meaning
        and set(event["applies_to"]) == targets
        and event["vocabularies"] == {},
        "Registration does not cover the installed schema and owner",
    )
    return event


def verify_bindings(control, versions):
    """Require the exact owner set and definition IDs for each version, including co-owners."""
    count = 0
    for row, approvals in versions:
        expected = sorted(
            (d["organization_id"], d["kind"], d["schema_version"], d["definition_id"])
            for d in approvals
        )
        actual = control.execute(
            """SELECT organization_id::text, kind, schema_version, definition_id::text
               FROM ext.definition_binding WHERE version_id=%s""",
            (row["version_id"],),
        ).fetchall()
        need(expected and sorted(actual) == expected, "Wrong definition binding")
        count += len(expected)
    need(count > 0, "No versions checked")
    return count
